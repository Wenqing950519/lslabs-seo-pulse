"""Replay synthetic examples through the same functions used by both MCP tools."""
import json
from datetime import date, timedelta
from pathlib import Path

from seo_pulse_mcp.checkup import build_checkup
from seo_pulse_mcp.connectors.fixture import FixtureGA4Connector
from seo_pulse_mcp.report import build_weekly_report
from seo_pulse_mcp.settings import load_settings

ROOT = Path(__file__).resolve().parent
# Other findings, e.g. A5 for a low CTR, are outside the claims being tested.
ALERTS = {"A1", "A2", "A3", "A10", "A11", "A12"}


def load_data(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def question_pack():
    questions = load_data("questions.json")
    answers = load_data("answers.json")
    cases = [{**q, **answers[q["id"]]} for q in questions.pop("questions")]
    return {**questions, "cases": cases}


def _days(start, values):
    for offset, count in enumerate(values):
        if count is not None:
            yield (start + timedelta(days=offset)).isoformat(), count


class _Search:
    """Separate property controls and visible query rows, just like the API."""
    def __init__(self, end, baseline, case):
        days = _days(end - timedelta(days=34), baseline * 4 + case["week"])
        self.control = [dict(date=day, clicks=n, impressions=200, position=4) for day, n in days]
        visible = case.get("visible_previous", []) + case.get("visible_current", [])
        self.detail = [dict(date=day, clicks=n, impressions=100, position=4, query="sample",
                            page="https://example.com/guide/") for day, n in _days(end - timedelta(days=13), visible)]

    def query(self, start, end, dimensions):
        source = self.control if dimensions == ["date"] else self.detail
        return [dict(row) for row in source if start <= row["date"] <= end]


class _Analytics(FixtureGA4Connector):
    def __init__(self, end, case):
        self.end = end.isoformat()
        self.thresholded = case.get("thresholded", False)
        before, after = case.get("sessions_per_day", [40, 40])
        days = _days(end - timedelta(days=13), [before] * 7 + [after] * 7)
        self.data = {"ga4": [dict(date=day, hostName="example.com", sessionSource="google", keyEvents=1,
                                  sessionDefaultChannelGroup="Organic Search", sessions=n) for day, n in days]}

    def report_with_metadata(self, start_date, end_date):
        result = super().report_with_metadata(start_date, end_date)
        if self.thresholded and end_date == self.end:
            result["metadata"]["pages"][0]["subject_to_thresholding"] = True
        return result


def _replay(data, case):
    end = date.fromisoformat(data["end_date"])
    settings = load_settings({"SEO_PULSE_CONNECTOR": "fixture", "SEO_PULSE_PRODUCTION_HOSTS": "example.com",
                              "SEO_PULSE_GSC_SITE_URL": data["site"]})
    args = _Search(end, data["baseline_week"], case), _Analytics(end, case), settings
    report = build_weekly_report(*args, end_date=data["end_date"])
    check = build_checkup(case["question"], *args, end_date=data["end_date"])
    source, metric = ("gsc", "clicks") if case["question"] == "search" else ("ga4", "sessions")
    totals = report["totals"][source]
    scope = report["data_scope"][source]
    result = {"previous": totals["previous"][metric], "current": totals["current"][metric],
              "checkup_previous": check["metrics"][metric]["previous"],
              "checkup_current": check["metrics"][metric]["current"],
              "status": scope["status"], "checkup_status": check["status"],
              "weekly_change": totals["change_pct"][metric],
              "checkup_change": check["metrics"][metric]["change_pct"],
              "alerts": sorted({f["rule"] for f in report["findings"]} & ALERTS)}
    if source == "gsc":
        result["missing_dates"] = scope["missing_dates"]["current"]
    if report["top_queries"]:
        first = report["top_queries"][0]
        result["detail_clicks"] = [first["previous_clicks"], first["clicks"]]
    return result


def _score(name, actual, expected):
    errors = [key for key, value in expected.items() if key not in actual or actual[key] != value]
    return {"id": name, "passed": not errors, "mismatches": errors, "expected": expected, "actual": actual}


def _share_example():
    # Arithmetic only. This is not a live generativeAi query.
    rows = next(q["rows"] for q in load_data("questions.json")["questions"] if q["id"] == "ai-share")
    shares, growth = [], []
    for clicks, total in [(rows[0], rows[1]), (rows[2], rows[3])]:
        shares.append([100 * clicks[j] / total[j] for j in (2, 3)])
        growth.append(100 * (clicks[3] - clicks[2]) / clicks[2])
    return _score("ai-share", {"share_pct": shares, "ai_growth_pct": growth},
                  {"share_pct": [[5, 10], [5, 10]], "ai_growth_pct": [100, 0]})


def evaluate(data=None):
    data = load_data("scenarios.json") if data is None else data
    yield _share_example()
    for name, case in data["cases"].items():
        expected = case["expected"]
        paired = {"checkup_" + key: expected[key] for key in ("status", "previous", "current")}
        yield _score(name, _replay(data, case), {**expected, **paired})
