"""Offline response checks for the weekly instructions, independent of model behavior."""
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from scripts.build_claude_plugin import build
from seo_pulse_mcp import server
from seo_pulse_mcp.caller import Caller, acting_for

ROOT = Path(__file__).resolve().parents[1]


def weekly_guides(tmp_path):
    # The web package replaces part of the canonical onboarding at build time.
    skill = "skills/seo-pulse/SKILL.md"
    with ZipFile(build(tmp_path)) as archive:
        yield archive.read(skill).decode()
    yield (ROOT / skill).read_text(encoding="utf-8")
    yield (ROOT / "skill/SKILL.md").read_text(encoding="utf-8")
    yield server.INSTRUCTIONS


def test_site_list_uses_original_site_url_and_preserves_fake_marker(monkeypatch, tmp_path):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    site, = server.list_sites()
    assert site["fake"] and "site_url" not in site
    weeks = server.gsc_compare_weeks("2026-10-11", dimensions=["date"], site_url=site["siteUrl"])
    assert "fixture" not in weeks and sum(row["clicks"] for row in weeks["current"]) == 28
    for guide in weekly_guides(tmp_path):
        assert "siteUrl" in guide and "site_url" in guide
        assert "fake" in guide and "fixture" in guide


def test_channel_breakdown_needs_only_ga4_comparison(monkeypatch, tmp_path):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    prop, = server.list_ga4_properties()
    assert prop["fake"]
    result = server.ga4_compare_weeks("2026-10-11", property_id=prop["property_id"],
                                      production_hosts=["example.com"])
    for period, expected in (("current", 140), ("previous", 280)):
        rows = result[period]
        assert result["data_quality"][period]["ga4_evaluable"]
        assert sum(r["sessions"] for r in rows if r["sessionDefaultChannelGroup"] == "Organic Search") == expected
    empty = server.ga4_compare_weeks("2027-03-28")
    assert empty["current"] == empty["previous"] == []
    for guide in weekly_guides(tmp_path):
        assert any("ga4_compare_weeks" in line and "sessionDefaultChannelGroup" in line and
                   "data_quality" in line and "sessions" in line for line in guide.splitlines())


def test_markdown_guidance_uses_visible_dates(monkeypatch, tmp_path):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    report = server.weekly_report(end_date="2026-10-11", format="markdown")
    assert "以下為假資料示範" in report and report.count("> 由 AI") == 2
    assert "本週 2026-10-05 – 2026-10-11｜上週 2026-09-28 – 2026-10-04" in report
    assert "前四週平均" in report
    for guide in weekly_guides(tmp_path):
        section = next(line for line in guide.splitlines() if 'weekly_report(format="markdown")' in line)
        assert all(label in section for label in ("本週", "上週", "前四週平均"))
        assert "periods" not in section


def test_json_guidance_matches_structured_periods(monkeypatch, tmp_path):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    report = server.weekly_report(end_date="2026-10-11", format="json")
    assert report["fixture"] and report["periods"]["baseline"]["weeks"] == 4
    for guide in weekly_guides(tmp_path):
        detail = next(line for line in guide.splitlines() if 'weekly_report(format="json")' in line)
        for period in report["periods"]:
            assert f"periods.{period}" in detail
        assert "weekly_report()" not in guide
        assert "核對 `periods`" not in guide


@pytest.mark.parametrize(("site", "prop", "error"), [
    ("example.com", "123456789", "site_url"),
    ("sc-domain:example.com", "G-ABC123", "property_id"),
    ("sc-domain:example.com", None, "list_ga4_properties"),
])
def test_invalid_hosted_selection_stops_before_reads(monkeypatch, site, prop, error):
    blocked = Mock(side_effect=AssertionError("Invalid selection must not access any source"))
    monkeypatch.setattr(server, "get_connectors", blocked)
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "google")
    with acting_for(Caller("test", "mock-token")), pytest.raises(ValueError, match=error):
        server.weekly_report(format="markdown", site_url=site, property_id=prop)
    blocked.assert_not_called()
