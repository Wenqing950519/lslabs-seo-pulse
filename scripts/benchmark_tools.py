"""Replay synthetic MCP workflows. Run from the repository with python -m scripts.benchmark_tools."""
import argparse
import asyncio
import hashlib
import json
import math
import os
import platform
import statistics
import sys
import threading
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

from seo_pulse_mcp import server
from seo_pulse_mcp.caller import Caller, acting_for
from seo_pulse_mcp.connectors.fixture import FixtureGA4Connector, FixtureGSCConnector
from seo_pulse_mcp.runtime import ToolRuntime


REPORT = {"end_date": "2026-10-11", "site_url": "sc-domain:example.com", "property_id": "123456789"}
WORKFLOWS = ("cold_weekly", "three_retries", "cached_weekly", "select_then_check", "empty_weekly")
DELAYS = {"query": 0.015, "report_with_metadata": 0.015, "list_sites": 0.015, "list_properties": 0.015}
# Five findings in this fixture have a traffic impact of 42. Windows and Linux
# libm differ by one ULP in their unweighted score. Both digests are from the
# unmodified base report. Select by the local math result and compare every byte.
REPORT_DIGEST = {
    2.633468455579586: "488b2371c9d856abd73a6ff36260987a14c15f71d548492d29c28b9c370de322",
    2.6334684555795866: "78f6fef9f0a189a68e1879b8d8ab3cb649417b2d44f97800df4247f211ca9a96",
}.get(1 + math.log10(1 + 42))
REPORT_CALLS = {"query": 4, "report_with_metadata": 2}
EXPECTED = {
    "cold_weekly": (REPORT_DIGEST, REPORT_CALLS),
    "three_retries": (REPORT_DIGEST, REPORT_CALLS),
    "cached_weekly": (REPORT_DIGEST, {}),
    "select_then_check": ("e5e8165b91c8d30695705558244b910043ed9f71e4e77963549e1ffb62ba712b",
                          {"list_sites": 1, "query": 1}),
    "empty_weekly": ("f96322bf1680203ad4d73a9acbcec0241704097810c154002412b7966df81765", REPORT_CALLS),
}


class Provider:
    def __init__(self):
        self.calls = Counter()
        self.lock = threading.Lock()

    def instrument(self, stack, cls, method):
        original = getattr(cls, method)

        def measured(instance, *args, **kwargs):
            with self.lock:
                self.calls[method] += 1
            time.sleep(DELAYS[method])
            return original(instance, *args, **kwargs)

        stack.enter_context(patch.object(cls, method, measured))


async def call(session, name, args):
    reply = await session.call_tool(name, args)
    if reply.isError:
        raise ValueError(f"{name} failed: {reply.content}")
    return reply.model_dump(mode="json", exclude_none=True)


async def workflow(session, name):
    if name == "select_then_check":
        sites = await call(session, "list_sites", {})
        site = sites["structuredContent"]["result"][0]["siteUrl"]
        return [sites, await call(session, "website_checkup", {"question": "search", "site_url": site,
                                                               "end_date": REPORT["end_date"]})]
    args = {**REPORT, "end_date": "2027-03-28"} if name == "empty_weekly" else REPORT
    count = 3 if name == "three_retries" else 1
    replies = await asyncio.gather(*(call(session, "weekly_report", args) for _ in range(count)))
    if any(reply != replies[0] for reply in replies):
        raise AssertionError("Identical logical requests returned different MCP content")
    return replies[0]


async def sample(name):
    runtime = ToolRuntime(max_concurrency=8, cache_seconds=900)
    provider = Provider()
    with ExitStack() as stack:
        stack.enter_context(acting_for(Caller("synthetic-owner", "synthetic-grant")))
        for cls, methods in [(FixtureGSCConnector, ("list_sites", "query")),
                             (FixtureGA4Connector, ("list_properties", "report_with_metadata"))]:
            for method in methods:
                provider.instrument(stack, cls, method)
        async with create_connected_server_and_client_session(server.build_mcp(runtime)) as session:
            if name == "cached_weekly":
                await call(session, "weekly_report", REPORT)
                provider.calls.clear()
            start = time.perf_counter()
            result = await workflow(session, name)
            duration_ms = (time.perf_counter() - start) * 1000
    data = json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return {"ms": round(duration_ms, 3), "calls": dict(provider.calls), "sha256": hashlib.sha256(data).hexdigest()}


async def measure(repeats):
    output = {"python": platform.python_version(), "repeats": repeats, "delays_seconds": DELAYS,
              "transport": "in-memory MCP client and server, fixture, process admission", "workloads": {}}
    for name in WORKFLOWS:
        await sample(name)
        rows = [await sample(name) for _ in range(repeats)]
        if len({r["sha256"] for r in rows}) != 1 or any(r["calls"] != rows[0]["calls"] for r in rows):
            raise AssertionError(f"Non-reproducible content or calls in {name}")
        times = sorted(r["ms"] for r in rows)
        output["workloads"][name] = {"mean_ms": statistics.mean(times), "p95_ms": times[math.ceil(.95 * repeats)-1],
                                     "calls": rows[0]["calls"], "sha256": rows[0]["sha256"], "samples": rows}
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verify", action="store_true")
    options = parser.parse_args()
    if options.repeats < 1:
        parser.error("--repeats must be positive")
    with patch.dict(os.environ, {"SEO_PULSE_CONNECTOR": "fixture"}, clear=True):
        report = asyncio.run(measure(options.repeats))
    if options.output:
        options.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for name, data in report["workloads"].items():
        print(f"{name:18} mean {data['mean_ms']:7.2f} ms  P95 {data['p95_ms']:7.2f} ms  {data['calls']}")
    if options.verify:
        for name, (digest, calls) in EXPECTED.items():
            result = report["workloads"][name]
            if result["sha256"] != digest or result["calls"] != calls:
                sys.exit(f"{name}: expected digest {digest} and reads {calls}, "
                         f"got {result['sha256']} and {result['calls']}")


if __name__ == "__main__":
    main()
