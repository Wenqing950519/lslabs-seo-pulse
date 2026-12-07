"""The MCP cache must deduplicate reads without sharing grants or failed admissions."""
import threading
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
    assert store.check_available.call_count == 4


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
