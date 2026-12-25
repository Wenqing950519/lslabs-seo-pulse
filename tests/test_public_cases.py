"""Check the examples a maintainer downloads, with no Google calls or credentials."""
import json
import subprocess
import sys
from pathlib import Path

from cases import evaluate, load_data, question_pack


def test_blind_questions_and_answers_stay_separate():
    questions = load_data("questions.json")
    assert questions["synthetic"] and len(questions["questions"]) >= 4
    assert not {"answer_index", "reason", "claim", "action"} & set().union(*questions["questions"])
    pack = question_pack()
    by_id = {c["id"]: c for c in pack["cases"]}
    assert len(by_id) == len(pack["cases"]) == len(load_data("answers.json"))
    assert [by_id[k]["answer_index"] for k in ("ai-share", "detail", "coverage", "ga4")] == [1, 0, 2, 1]
    assert by_id["ai-share"]["tested"] is False
    for item in by_id.values():
        assert 0 <= item["answer_index"] < len(item["options"])
        assert item["url"].startswith("https://")
        assert all(len(item[key]) == 2 for key in ("title", "claim", "action", "reason"))


def test_quiz_tables_match_the_replayed_numbers():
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


def test_wrong_expected_value_is_reported():
    data = load_data("scenarios.json")
    data["cases"]["gap"]["expected"]["weekly_change"] = -40
    result = next(r for r in evaluate(data) if r["id"] == "gap")
    assert not result["passed"] and "weekly_change" in result["mismatches"]


def test_cli_does_not_use_configured_google_account(monkeypatch, tmp_path):
    monkeypatch.setenv("SEO_PULSE_CONNECTOR", "google")
    monkeypatch.setenv("SEO_PULSE_PRODUCTION_HOSTS", "do-not-use.invalid")
    html = tmp_path / "quiz.html"
    run = subprocess.run([sys.executable, "-m", "cases", "--json", "--html", str(html)],
                         cwd=Path(__file__).resolve().parents[1], capture_output=True, check=True)
    results = json.loads(run.stdout)
    assert len(results) >= 8 and all(r["passed"] for r in results)
    page = html.read_text(encoding="utf-8")
    assert "do-not-use.invalid" not in page and "AI 點擊占比" in page and "fff0719" not in page
    assert "__CASE_DATA__" not in page
