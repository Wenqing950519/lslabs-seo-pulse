"""Run from a source checkout with python -m cases."""
import argparse
import json
from pathlib import Path
import sys

from . import ROOT, evaluate, question_pack


def main():
    parser = argparse.ArgumentParser(description="Replay offline SEO Pulse examples with synthetic data.")
    parser.add_argument("--json", action="store_true", help="show expected and observed values")
    parser.add_argument("--html", type=Path, help="write the bilingual offline quiz to a new HTML file")
    options = parser.parse_args()
    results = list(evaluate())
    if options.json:
        sys.stdout.write(json.dumps(results, indent=2) + "\n")
    else:
        for result in results:
            verdict = "PASS" if result["passed"] else "FAIL"
            sys.stdout.write(f"{verdict}  {result['id']}  {json.dumps(result['actual'])}\n")
            if not result["passed"]:
                sys.stdout.write(f"Expected {result['expected']}\n")
    if not all(r["passed"] for r in results):
        return 1
    if options.html:
        template = (ROOT / "quiz.template.html").read_text(encoding="utf-8")
        payload = json.dumps(question_pack(), ensure_ascii=False).replace("<", "\\u003c")
        with options.html.open("x", encoding="utf-8") as out:
            out.write(template.replace("__CASE_DATA__", payload))
    return 0


if __name__ == "__main__":
    sys.exit(main())
