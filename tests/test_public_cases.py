"""Check the examples a maintainer downloads, with no Google calls or credentials."""
import json
import subprocess
import sys
from pathlib import Path

from cases import evaluate, load_data


def test_blind_questions_and_answers_stay_separate():
    questions = load_data("questions.json")
    assert questions["synthetic"] and len(questions["questions"]) >= 4
    assert not {"options", "answer_index", "reason", "claim", "action"} & set().union(*questions["questions"])
    answers = load_data("answers.json")
    assert len(answers) == len(questions["questions"])
    assert answers["ai-share"]["tested"] is False
    for question in questions["questions"]:
        item = answers[question["id"]]
        assert "answer_index" not in item and len(question["title"]) == 2
        assert item["url"].startswith("https://")
        assert all(len(item[key]) == 2 for key in ("claim", "action", "reason"))


def test_open_questions_match_the_replayed_numbers():
    questions = {q["id"]: [r[2:] for r in q["rows"]] for q in load_data("questions.json")["questions"]}
    results = {r["id"]: r["actual"] for r in evaluate()}
    assert questions["detail"][0] == results["detail"]["detail_clicks"]
    for q, i, case in [("detail", 1, "detail"), ("coverage", 0, "gap"), ("coverage", 2, "loss"), ("ga4", 0, "ga4")]:
        actual = results[case]
        assert questions[q][i] == [actual["previous"], actual["current"]]
        if q != "ga4":
            assert questions[q][i+1] == [7, 7-len(actual["missing_dates"])]


def test_case_runner_rejects_false_claims_and_preserves_real_drops():
    results = {r["id"]: r for r in evaluate()}
    assert all(r["passed"] for r in results.values())
    assert results["gap"]["actual"]["weekly_change"] is None
    assert results["loss"]["actual"]["weekly_change"] == -40
    assert results["restored"]["actual"]["weekly_change"] == 0
    assert results["ga4"]["actual"]["checkup_change"] is None
    assert results["detail"]["actual"]["weekly_change"] == 0
    assert results["ai-share"]["actual"]["ai_growth_pct"] == [100, 0]
    for name in ("gap", "empty", "ga4"):
        assert "%" not in results[name]["actual"]["answer"]
    for name, pct in (("loss", "40.0%"), ("zero", "100.0%")):
        assert pct in results[name]["actual"]["answer"]
    assert "門檻" in results["ga4"]["actual"]["answer"]
    assert "2026-10-18" in results["gap"]["actual"]["answer"]
    assert "未知" in results["empty"]["actual"]["answer"]


def test_wrong_expected_value_is_reported():
    data = load_data("scenarios.json")
    data["cases"]["gap"]["expected"]["weekly_change"] = -40
    result = next(r for r in evaluate(data) if r["id"] == "gap")
    assert not result["passed"] and "weekly_change" in result["mismatches"]


def test_cli_does_not_use_configured_google_account(monkeypatch, tmp_path):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "google")
    monkeypatch.setenv("SEO_PULSE_PRODUCTION_HOSTS", "do-not-use.invalid")
    run = subprocess.run([sys.executable, "-m", "cases", "--json"],
                         cwd=Path(__file__).resolve().parents[1], capture_output=True, check=True)
    results = json.loads(run.stdout)
    assert len(results) >= 8 and all(r["passed"] for r in results)
    assert b"do-not-use.invalid" not in run.stdout
    assert not list((Path(__file__).resolve().parents[1] / "cases").glob("*.html"))
    removed = subprocess.run([sys.executable, "-m", "cases", "--html", str(tmp_path / "page.html")],
                             cwd=Path(__file__).resolve().parents[1], capture_output=True)
    assert removed.returncode == 2 and not list(tmp_path.iterdir())
