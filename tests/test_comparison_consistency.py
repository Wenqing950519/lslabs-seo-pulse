"""The same site and dates must support the same claims in either entry point."""
from datetime import date, timedelta

import pytest

from seo_pulse_mcp import server
from seo_pulse_mcp.checkup import build_checkup
from seo_pulse_mcp.render import render_markdown
from seo_pulse_mcp.report import build_weekly_report
from seo_pulse_mcp.settings import load_settings
from test_measurement_scope import QualityGA4, ScopedGSC, row

END = date(2026, 10, 18)
SETTINGS = load_settings({"SEO_PULSE_PRODUCTION_HOSTS": "example.com"})


def _controls():
    return [row((END - timedelta(days=d)).isoformat(), 5 if d < 7 else 10, 50 if d < 7 else 100)
            for d in range(35)]


def _compare(rows):
    sources = ScopedGSC(rows, []), QualityGA4(), SETTINGS
    check = build_checkup("search", *sources, end_date=END.isoformat())
    weekly = build_weekly_report(*sources, end_date=END.isoformat())
    assert check["scope"]["returned_days"] == weekly["data_scope"]["gsc"]["returned_days"]
    assert check["status"] == weekly["data_scope"]["gsc"]["status"]
    for metric, change in check["metrics"].items():
        assert change["change_pct"] == weekly["totals"]["gsc"]["change_pct"][metric]
    return check, weekly


@pytest.mark.parametrize("offset", [0, 2, 6, 7, 13])
def test_missing_day_blocks_site_comparison_and_alerts_in_both_formats(offset):
    rows = _controls()
    missing = rows.pop(offset)["date"]
    check, weekly = _compare(rows)
    assert check["status"] == "limited" and missing in " ".join(check["limits"])
    totals = weekly["totals"]["gsc"]
    assert totals["current"]["clicks"] == (30 if offset < 7 else 35)
    assert set(totals["change_pct"].values()) == {None}
    assert not {"A1", "A2"} & {f["rule"] for f in weekly["findings"]}
    assert "A1/A2" in {n["rules"] for n in weekly["not_evaluated"]}
    md = render_markdown(weekly)
    assert missing in md and "| 無法計算 |" in md and "A1 全站" not in md
    if offset == 2:
        assert any(f["rule"] == "A14" for f in weekly["findings"])


def test_partial_baseline_only_withholds_baseline_claims():
    _, report = _compare(_controls()[:-1])
    assert report["totals"]["gsc"]["change_pct"]["clicks"] == -50
    assert report["totals"]["gsc"]["baseline_weekly_avg"] is None
    assert not {"A1", "A2"} & {f["rule"] for f in report["findings"]}
    assert "27/28" in render_markdown(report)


def test_explicit_zero_day_counts_as_observed_and_true_loss_is_visible():
    rows = _controls()
    rows[0].update(clicks=0, impressions=0)
    check, report = _compare(rows)
    assert check["status"] == "comparable"
    assert report["totals"]["gsc"]["baseline_weekly_avg"]["clicks"] == 70
    assert {"A1", "A2"} <= {f["rule"] for f in report["findings"]}
    assert "A1 全站" in render_markdown(report)


def test_duplicate_date_does_not_replace_missing_day():
    rows = _controls()
    rows[0] = rows[1]
    check, _ = _compare(rows)
    assert check["status"] == "limited" and check["scope"]["returned_days"]["current"] == 6


@pytest.mark.parametrize("end", ["2026-10-10", "2026-10-12"])
def test_ga4_fixture_out_of_bounds_retains_values_without_changes(monkeypatch, end):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    report = server.weekly_report(end)
    assert not report["data_scope"]["ga4"]["periods_comparable"]
    assert report["data_scope"]["ga4"]["status"] == "limited"
    for question, key in [("actions", "key_events"), ("traffic", "sessions")]:
        check = server.website_checkup(question, end_date=end)
        assert check["status"] == "limited"
        assert report["totals"]["ga4"]["current"][key] == check["metrics"][key]["current"]
        assert report["totals"]["ga4"]["change_pct"][key] is None
    assert not {"A10", "A11", "A12"} & {f["rule"] for f in report["findings"]}
    assert "示範資料僅涵蓋" in render_markdown(report)


def test_fixture_defaults_select_same_period(monkeypatch):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    report = server.weekly_report()
    for q in ("search", "traffic", "actions"):
        check = server.website_checkup(q)
        for period in ("previous", "current"):
            assert check["periods"][period] == report["periods"][period]


def test_missing_week_stays_unknown_and_no_synthetic_zero():
    check, report = _compare(_controls()[7:])
    assert check["status"] == "insufficient_data"
    assert report["totals"]["gsc"]["current"]["clicks"] is None
    assert "-100.0%" not in render_markdown(report)


@pytest.mark.parametrize("args", [{}, {"site_url": "sc-domain:client.invalid", "property_id": "42"}])
def test_switching_back_to_fixture_never_labels_the_sample_as_a_real_site(monkeypatch, args):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    monkeypatch.setenv("SEO_PULSE_PRODUCTION_HOSTS", "client.invalid")
    monkeypatch.setenv("SEO_PULSE_GSC_SITE_URL", "sc-domain:client.invalid")
    monkeypatch.setenv("SEO_PULSE_CANONICAL_ORIGIN", "https://client.invalid")
    check = server.website_checkup("traffic", **args)
    report = server.weekly_report(**args)
    assert check["site"] == report["site"] == "https://example.com"
    assert "client.invalid" not in str(report)
    assert check["metrics"]["sessions"]["current"] == report["totals"]["ga4"]["current"]["sessions"] == 140
    assert (server.FIXTURE_IGNORED in report["warnings"]) == bool(args)


def test_no_cross_period_detail_alerts_on_incomplete_search_window(monkeypatch):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    report = server.weekly_report("2026-10-12")
    hits = {f["rule"]: f for f in report["findings"]}
    assert not {"A3", "A4"} & hits.keys()
    assert "A3/A4" in {n["rules"] for n in report["not_evaluated"]}
    assert hits["A6"]["current"] == 12
    assert hits["A6"]["change_pct"] is None and hits["A6"]["previous"] is None
    assert "-62.5%" not in render_markdown(report)


def test_channel_comparison_has_the_same_sample_limits_as_checkup(monkeypatch):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    quality = server.ga4_compare_weeks("2026-10-12")["data_quality"]
    assert quality["previous"]["ga4_evaluable"]
    assert not quality["current"]["ga4_evaluable"]
    assert "示範資料僅涵蓋" in " ".join(quality["current"]["ga4_warnings"])
