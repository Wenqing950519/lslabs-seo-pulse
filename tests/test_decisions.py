"""Check the claim and its next action, independent of any model's wording."""
from datetime import date, timedelta

import pytest

from seo_pulse_mcp import server
from seo_pulse_mcp.connectors.fixture import FixtureGA4Connector, FixtureGSCConnector


@pytest.fixture(autouse=True)
def fixture_only(monkeypatch):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")


def test_discovery_distinguishes_reporting_from_a_question():
    assert "google_outcomes" in server.INSTRUCTIONS
    for tool in (server.gsc_query, server.gsc_compare_weeks, server.ga4_report,
                 server.ga4_compare_weeks, server.weekly_report):
        assert "website_checkup" in tool.__doc__
    assert "end_date" in server.website_checkup.__doc__


def test_gap_prioritises_dates_and_never_switches_end_date():
    r = server.website_checkup("search", end_date="2026-10-12")
    assert r["periods"]["current"]["end"] == "2026-10-12"
    assert r["scope"]["returned_days"] == {"previous": 7, "current": 6}
    assert r["decision"]["priority"] == "check_coverage"
    assert "2026-10-12" in r["next_step"] and "%" not in r["answer"]
    assert r["metrics"]["clicks"] == {"previous": 64, "current": 24, "change_pct": None}


def test_search_diagnosis_uses_only_property_controls(monkeypatch):
    query = FixtureGSCConnector.query
    calls = []

    def tracked(self, start, end, dimensions):
        calls.append(dimensions)
        return query(self, start, end, dimensions)

    monkeypatch.setattr(FixtureGSCConnector, "query", tracked)
    r = server.website_checkup("search", end_date="2026-10-11")
    assert calls == [["date"]]
    assert r["decision"]["priority"] == "inspect_visibility"
    assert r["metrics"]["position"]["current"] == 12
    assert "曝光" in r["answer"] and "排名" in r["answer"]
    assert "排名" in r["next_step"] and "改版" not in r["answer"]


@pytest.mark.parametrize(("new", "expected"), [(4, "inspect_ctr"), (10, "monitor"), (15, "monitor")])
def test_search_priorities_follow_evidence_not_the_fixture(monkeypatch, new, expected):
    def rows(self, start, end, dimensions):
        first = date.fromisoformat(start)
        return [dict(date=str(first + timedelta(days=n)), clicks=10 if n < 28 else new,
                     impressions=100, position=5) for n in range(56)]
    monkeypatch.setattr(FixtureGSCConnector, "query", rows)
    r = server.website_checkup("search", days=28, end_date="2026-12-01")
    assert r["decision"]["priority"] == expected


def test_google_outcomes_excludes_other_sources_and_separates_orders(monkeypatch):
    read = FixtureGA4Connector.report_with_metadata

    def extra(self, start, end):
        report = read(self, start, end)
        row = report["rows"][0]
        report["rows"] += [dict(row, sessions=8888, sessionSource="bing"),
                           dict(row, sessions=9999, sessionDefaultChannelGroup="Paid Search")]
        return report

    monkeypatch.setattr(FixtureGA4Connector, "report_with_metadata", extra)
    r = server.website_checkup("google_outcomes")
    assert r["decision"]["priority"] == "verify_outcomes"
    assert r["metrics"]["sessions"]["current"] == 140
    assert r["metrics"]["key_events"]["previous"] == 14
    assert r["metrics"]["events_per_100_sessions"]["current"] == 5
    assert "訂單" in r["next_step"] and "後台" in r["next_step"]
    assert "因果" in r["answer"] and "轉換率" not in r["answer"]


@pytest.mark.parametrize("mode", ["limited", "missing", "zero", "missing_events"])
def test_google_outcomes_quality_and_zero_denominator(monkeypatch, mode):
    read = FixtureGA4Connector.report_with_metadata

    def altered(self, start, end):
        report = read(self, start, end)
        if end == "2026-10-11":
            if mode == "limited":
                report["metadata"]["pages"][0]["subject_to_thresholding"] = True
            for row in report["rows"]:
                if mode == "missing":
                    row["sessionSource"] = "bing"
                if mode == "zero":
                    row["sessions"] = 0
                if mode == "missing_events":
                    row.pop("keyEvents", None)
        return report

    monkeypatch.setattr(FixtureGA4Connector, "report_with_metadata", altered)
    r = server.website_checkup("google_outcomes")
    assert r["metrics"]["events_per_100_sessions"]["current"] is None
    if mode != "zero":
        assert r["status"] != "comparable"
        assert all(m["change_pct"] is None for m in r["metrics"].values())
        assert "%" not in r["answer"]
    if mode == "missing":
        assert r["metrics"]["sessions"]["current"] is None
