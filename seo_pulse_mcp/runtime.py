"""How registered tools execute: off the event loop, for one caller, inside cost limits.

The tool functions are synchronous and call Google over blocking HTTP, so each call
runs in a worker thread (bounded by `max_concurrency`) instead of stalling every other
request on the event loop. Hosted call budgets are reserved in a shared atomic
store before Google runs, including across restarts and overlapping revisions.
Concurrency and short result caches remain per process. Local use keeps limits off.
"""
import hashlib
import json
import threading
import time
from collections import OrderedDict, deque
from concurrent.futures import Future

import anyio
import anyio.lowlevel
import anyio.to_thread

from . import events
from .admission import AdmissionUnavailable, LimitExceeded, state_call
from .caller import acting_for

LOCAL_SUBJECT = "local"


class _PendingRead:
    def __init__(self):
        self.ready = anyio.Event()
        self.result = Future()


class ToolRuntime:
    def __init__(self, max_concurrency=8, per_minute=0, per_day=0, daily_total=0,
                 cache_seconds=0, cache_entries=256, clock=time.monotonic, wall=time.time,
                 shared_store=None, require_shared=False):
        self.max_concurrency = max_concurrency
        self.per_minute, self.per_day, self.daily_total = per_minute, per_day, daily_total
        self.cache_seconds, self.cache_entries = cache_seconds, cache_entries
        self._clock, self._wall = clock, wall
        self.shared_store, self.require_shared = shared_store, require_shared
        # One limiter per event loop: a limiter bound to another loop would block forever.
        self._limiter = anyio.lowlevel.RunVar(f"seo_pulse_limiter_{id(self)}")
        self._pending = anyio.lowlevel.RunVar(f"seo_pulse_pending_{id(self)}")
        self._lock = threading.Lock()
        self._recent = {}  # subject -> deque of call times within the last minute
        self._daily = {}  # (day, subject) -> count; (day, None) -> process total
        self._cache = OrderedDict()  # key -> (expires_at, result)

    def _day(self):
        return int(self._wall() // 86400)

    def _admit(self, subject):
        """Count one call and return today's process total, or raise the limit the caller hit."""
        now, day = self._clock(), self._day()
        with self._lock:
            for key in [k for k in self._daily if k[0] != day]:
                del self._daily[key]
            if self.daily_total and self._daily.get((day, None), 0) >= self.daily_total:
                raise LimitExceeded("daily_total", "SEO Pulse 今日的總呼叫量已達上限，請明天再試。")
            if self.per_day and self._daily.get((day, subject), 0) >= self.per_day:
                raise LimitExceeded("per_day", f"你今日已使用 {self.per_day} 次 SEO Pulse 工具，已達上限，請明天再試。")
            recent = self._recent.setdefault(subject, deque())
            while recent and now - recent[0] >= 60:
                recent.popleft()
            if self.per_minute and len(recent) >= self.per_minute:
                raise LimitExceeded("per_minute", f"呼叫太頻繁：每分鐘最多 {self.per_minute} 次，請稍後再試。")
            recent.append(now)
            self._daily[(day, subject)] = self._daily.get((day, subject), 0) + 1
            self._daily[(day, None)] = self._daily.get((day, None), 0) + 1
            return self._daily[(day, None)]

    def _cache_key(self, caller, name, arguments):
        grant = None if caller is None else (
            caller.subject, hashlib.sha256(caller.google_refresh_token.encode()).digest(),
            getattr(caller, "review_workspace", False))
        return grant, name, json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)

    def _cached(self, key):
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > self._clock():
                self._cache.move_to_end(key)
                return True, hit[1]
            self._cache.pop(key, None)
            return False, None

    def _store(self, key, result):
        with self._lock:
            self._cache[key] = (self._clock() + self.cache_seconds, result)
            while len(self._cache) > self.cache_entries:
                self._cache.popitem(last=False)

    async def _reuse(self, caller, result, joined):
        if caller is not None and self.shared_store is not None:
            await state_call(self.shared_store.check_available)
        return result, "cached", joined

    async def _cached_call(self, key, caller, execute):
        # RunVar scopes notifications to their own event loop. No await occurs
        # between inspecting a pending read and claiming leadership.
        pending = self._pending.get(None)
        if pending is None:
            pending = {}
            self._pending.set(pending)
        while True:
            hit, result = self._cached(key)
            if hit:
                return await self._reuse(caller, result, False)
            flight = pending.get(key)
            if flight is None:
                break
            await flight.ready.wait()
            if flight.result.done():
                return await self._reuse(caller, flight.result.result(), True)
            # The owner was cancelled before getting a result. Elect a new owner.
        flight = pending[key] = _PendingRead()
        try:
            result = await execute()
            self._store(key, result)
            flight.result.set_result(result)
            return result, "ok", False
        except Exception as exc:
            flight.result.set_exception(exc)
            raise
        finally:
            del pending[key]
            flight.ready.set()

    async def _execute(self, caller, call, fields):
        limiter = self._limiter.get(None)
        if limiter is None:
            limiter = anyio.CapacityLimiter(self.max_concurrency)
            self._limiter.set(limiter)
        async with limiter:
            if caller is not None:
                subject = caller.subject
                if self.shared_store is not None:
                    fields["day_total"] = await state_call(lambda: self.shared_store.admit(
                        subject, per_minute=self.per_minute, per_day=self.per_day, daily_total=self.daily_total))
                else:
                    fields["day_total"] = self._admit(subject)
            return await anyio.to_thread.run_sync(call)

    async def run(self, name, function, arguments, caller):
        subject = caller.subject if caller else LOCAL_SUBJECT
        started = self._clock()
        fields = {}

        def log(outcome, severity="INFO", **details):
            if caller is not None:
                events.emit("tool_call", severity, tool=name, outcome=outcome, subject=events.subject_hash(subject),
                            duration_ms=round((self._clock() - started) * 1000), **fields, **details)

        def call():
            with acting_for(caller):
                return function(**arguments)

        async def execute():
            return await self._execute(caller, call, fields)

        try:
            if caller is not None and self.require_shared and self.shared_store is None:
                raise AdmissionUnavailable()
            if self.cache_seconds:
                key = self._cache_key(caller, name, arguments)
                result, outcome, joined = await self._cached_call(key, caller, execute)
            else:
                result, outcome, joined = await execute(), "ok", False
        except LimitExceeded as exc:
            log("limited", "WARNING", limit=exc.limit)
            raise
        except Exception as exc:
            log("error", "WARNING" if isinstance(exc, ValueError) else "ERROR", error_type=type(exc).__name__)
            raise
        log(outcome, joined=joined)
        return result
