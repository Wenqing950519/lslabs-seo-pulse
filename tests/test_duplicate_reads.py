"""The MCP cache must deduplicate reads without sharing grants or failed admissions."""
import threading
import time
from unittest.mock import Mock

import anyio
import pytest

from seo_pulse_mcp.admission import AdmissionUnavailable
from seo_pulse_mcp.caller import Caller
from seo_pulse_mcp.runtime import ToolRuntime


@pytest.mark.anyio
async def test_simultaneous_retries_reserve_and_read_once():
    gate, started = threading.Event(), threading.Event()
    store = Mock(admit=Mock(return_value=1))
    runtime = ToolRuntime(cache_seconds=60, shared_store=store, require_shared=True)
    caller = Caller("owner", "grant")
    results = []

    def query():
        started.set()
        assert gate.wait(4)
        return {"clicks": 0}

    async def request():
        results.append(await runtime.run("query", query, {}, caller))

    async with anyio.create_task_group() as tasks:
        for _ in range(5):
            tasks.start_soon(request)
        assert await anyio.to_thread.run_sync(started.wait, 4)
        await anyio.sleep(0.03)
        gate.set()
    assert results == [{"clicks": 0}] * 5
    assert store.admit.call_count == 1
    assert store.check_available.call_count == 1


@pytest.mark.anyio
async def test_many_followers_share_one_availability_read_within_the_store_worker_limit():
    # The shared store runs at most eight reads at a time and refuses the ninth outright.
    gate, started = threading.Event(), threading.Event()
    reading = threading.BoundedSemaphore(8)

    def check_available():
        if not reading.acquire(blocking=False):
            raise AdmissionUnavailable()
        try:
            time.sleep(0.05)
        finally:
            reading.release()

    store = Mock(admit=Mock(return_value=1), check_available=Mock(side_effect=check_available))
    runtime = ToolRuntime(cache_seconds=60, shared_store=store, require_shared=True)
    caller = Caller("owner", "grant")
    results = []

    def query():
        started.set()
        assert gate.wait(4)
        return {"clicks": 0}

    async def request():
        results.append(await runtime.run("query", query, {}, caller))

    async with anyio.create_task_group() as tasks:
        for _ in range(21):
            tasks.start_soon(request)
        assert await anyio.to_thread.run_sync(started.wait, 4)
        await anyio.sleep(0.03)
        gate.set()
    assert results == [{"clicks": 0}] * 21
    assert store.check_available.call_count == 1
    # Later callers find the result cached; arriving together, they share one read as well.
    async with anyio.create_task_group() as tasks:
        for _ in range(12):
            tasks.start_soon(request)
    assert len(results) == 33
    assert store.check_available.call_count == 2


@pytest.mark.anyio
async def test_a_failed_availability_read_refuses_every_follower_and_is_not_kept():
    store = Mock(admit=Mock(return_value=1))
    runtime = ToolRuntime(cache_seconds=60, shared_store=store, require_shared=True)
    caller = Caller("owner", "grant")
    assert await runtime.run("query", lambda: 7, {}, caller) == 7
    refused = []

    def unavailable():
        time.sleep(0.05)
        raise AdmissionUnavailable()

    async def request():
        try:
            await runtime.run("query", lambda: 7, {}, caller)
        except AdmissionUnavailable:
            refused.append(True)

    store.check_available.side_effect = unavailable
    async with anyio.create_task_group() as tasks:
        for _ in range(3):
            tasks.start_soon(request)
    assert refused == [True] * 3
    store.check_available.side_effect = None
    assert await runtime.run("query", lambda: 7, {}, caller) == 7


@pytest.mark.anyio
async def test_new_google_grant_and_local_mode_do_not_inherit_cached_data():
    runtime = ToolRuntime(cache_seconds=60)
    for caller, value in [(Caller("local", "first"), 1), (Caller("local", "second"), 2), (None, 3)]:
        assert await runtime.run("sites", lambda current=value: current, {}, caller) == value


@pytest.mark.anyio
async def test_failure_releases_work_and_unavailable_store_blocks_cached_result():
    store = Mock(admit=Mock(return_value=1))
    runtime = ToolRuntime(cache_seconds=60, shared_store=store, require_shared=True)
    caller = Caller("owner", "grant")
    query = Mock(side_effect=[ValueError("invalid data"), {"clicks": None}])
    with pytest.raises(ValueError, match="invalid data"):
        await runtime.run("query", query, {}, caller)
    assert await runtime.run("query", query, {}, caller) == {"clicks": None}
    store.check_available.side_effect = AdmissionUnavailable()
    with pytest.raises(AdmissionUnavailable):
        await runtime.run("query", query, {}, caller)
    assert query.call_count == 2


@pytest.mark.anyio
async def test_cancelled_owner_waiting_for_capacity_releases_the_next_reader():
    runtime = ToolRuntime(max_concurrency=1, cache_seconds=60)
    busy, release = threading.Event(), threading.Event()
    leader_ready, follower_ready = anyio.Event(), anyio.Event()
    results = []
    query = Mock(return_value=7)

    def occupy():
        busy.set()
        return release.wait(4)

    async def first(scope):
        with scope:
            leader_ready.set()
            await runtime.run("query", query, {}, None)

    async def retry():
        follower_ready.set()
        results.append(await runtime.run("query", query, {}, None))

    with anyio.fail_after(5):
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(runtime.run, "busy", occupy, {}, None)
            assert await anyio.to_thread.run_sync(busy.wait, 4)
            scope = anyio.CancelScope()
            tasks.start_soon(first, scope)
            await leader_ready.wait()
            tasks.start_soon(retry)
            await follower_ready.wait()
            scope.cancel()
            release.set()
    assert results == [7]
    query.assert_called_once()
