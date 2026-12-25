import pytest

from seo_pulse_mcp import server
from seo_pulse_mcp.caller import Caller, acting_for
from seo_pulse_mcp.connectors.fixture import FixtureGA4Connector, FixtureGSCConnector


@pytest.mark.parametrize(("question", "metric", "previous", "current"), [
    ("search", "clicks", 70, 28), ("traffic", "sessions", 280, 140), ("actions", "key_events", 14, 7),
])
def test_each_question_uses_only_its_source(monkeypatch, question, metric, previous, current):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    def unused(*args, **kwargs):
        pytest.fail("unrelated source was queried")
    if question == "search":
        monkeypatch.setattr(FixtureGA4Connector, "report_with_metadata", unused)
    else:
        monkeypatch.setattr(FixtureGSCConnector, "query", unused)
    result = server.website_checkup(question, end_date="2026-10-11")
    assert result["fixture"] and result["status"] == "comparable"
    assert result["metrics"][metric] == {"previous": previous, "current": current, "change_pct": (current / previous - 1) * 100}
    assert result["next_step"]
    answer = result["answer"]
    assert "示範資料" in answer and result["source"] in answer and "example.com" in answer
    assert all(date in answer for period in result["periods"].values() for date in period.values())
    assert str(previous) in answer and str(current) in answer and answer.endswith(result["next_step"])
    assert ("60.0%" if question == "search" else "50.0%") in answer
    if question == "traffic":
        assert "自然搜尋" in answer
        assert result["channel_change"] == {"channel": "Organic Search", "previous": 280, "current": 140}
    if question == "actions":
        assert "關鍵事件" in answer and "訂單" in answer
        assert any("訂單" in note for note in result["limits"])


def test_absent_rows_are_unknown_and_dates_are_explicit(monkeypatch):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    result = server.website_checkup("search", end_date="2027-03-28", days=28)
    assert result["status"] == "insufficient_data"
    assert result["periods"]["current"] == {"start": "2027-03-01", "end": "2027-03-28"}
    assert result["metrics"]["clicks"] == {"previous": None, "current": None, "change_pct": None}
    assert server.website_checkup("traffic")["periods"]["current"]["end"] == "2026-10-11"


@pytest.mark.parametrize(("question", "metric", "observed"), [
    ("traffic", "sessions", (280, 140)), ("actions", "key_events", (14, 7)),
])
def test_a_partial_ga4_sample_cannot_establish_a_28_day_change(monkeypatch, question, metric, observed):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    report = server.website_checkup(question, end_date="2026-11-01", days=28)
    assert report["status"] == "limited"
    assert report["metrics"][metric] == {"previous": observed[0], "current": observed[1], "change_pct": None}
    assert report["scope"]["sample_dates"] == {"start": "2026-09-28", "end": "2026-10-11"}
    assert report["channel_change"] is None
    assert "示範" in report["next_step"]


def test_live_ga4_does_not_require_one_event_row_for_every_date(monkeypatch):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "google")
    monkeypatch.setattr(server, "get_connectors", lambda *a, **kw: (None, FixtureGA4Connector()))
    report = server.website_checkup("traffic", site_url="sc-domain:example.com", property_id="1234",
                                    end_date="2026-11-01", days=28)
    assert report["status"] == "comparable" and "sample_dates" not in report["scope"]
    assert "示範" not in report["answer"]


def test_restricted_ga4_comparison_returns_observations_only(monkeypatch):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    read = FixtureGA4Connector.report_with_metadata
    def restricted(connector, start, end):
        bundle = read(connector, start, end)
        bundle["metadata"]["pages"][0]["subject_to_thresholding"] = True
        return bundle
    monkeypatch.setattr(FixtureGA4Connector, "report_with_metadata", restricted)
    result = server.website_checkup("traffic", end_date="2026-10-11")
    assert result["status"] == "limited" and result["channel_change"] is None
    assert result["metrics"]["sessions"] == {"previous": 280, "current": 140, "change_pct": None}


def test_partial_search_days_do_not_prove_a_change(monkeypatch):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "fixture")
    query = FixtureGSCConnector.query
    def partial(connector, start, end, dimensions):
        return [r for r in query(connector, start, end, dimensions) if r["date"] != "2026-10-06"]
    monkeypatch.setattr(FixtureGSCConnector, "query", partial)
    result = server.website_checkup("search", end_date="2026-10-11")
    assert result["scope"]["returned_days"]["current"] == 6
    assert result["status"] == "limited" and result["metrics"]["clicks"]["change_pct"] is None
    assert "2026-10-06" in result["answer"] and "%" not in result["answer"]
    assert "6 天" in result["answer"] and "無法判斷" in result["answer"]


def test_mcp_provides_conversation_guidance_without_a_skill():
    guide = server.mcp.instructions
    for term in ("answer", "search", "traffic", "actions", "直接在對話", "next_step"):
        assert term in guide


def test_hosted_checkup_requires_only_the_selected_source(monkeypatch):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "google")
    monkeypatch.setattr(server, "get_connectors", lambda *args, **kwargs: (FixtureGSCConnector(), FixtureGA4Connector()))
    with acting_for(Caller("test", "mock-token")):
        with pytest.raises(ValueError, match="list_sites"):
            server.website_checkup("search")
        with pytest.raises(ValueError, match="list_ga4_properties"):
            server.website_checkup("traffic")
        assert server.website_checkup("search", site_url="sc-domain:example.com", end_date="2026-10-11")["metrics"]["clicks"]["current"] == 28
        assert server.website_checkup("traffic", production_hosts=["example.com"], property_id="1234",
                                     end_date="2026-10-11")["metrics"]["sessions"]["current"] == 140
