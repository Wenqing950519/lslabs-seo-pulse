"""Run from a source checkout with python -m cases."""
import argparse
import json
import sys

from . import evaluate


def main():
    parser = argparse.ArgumentParser(description="Replay offline SEO Pulse examples with synthetic data.")
    parser.add_argument("--json", action="store_true", help="show expected and observed values")
    options = parser.parse_args()
    results = list(evaluate())
    if options.json:
        sys.stdout.write(json.dumps(results, indent=2) + "\n")
    else:
        for result in results:
            verdict = "PASS" if result["passed"] else "FAIL"
            actual = result["actual"]
            sys.stdout.write(f"{verdict}  {result['id']}\n{actual.get('answer') or json.dumps(actual)}\n\n")
            if not result["passed"]:
                sys.stdout.write(f"Expected {result['expected']}\n")
    if not all(r["passed"] for r in results):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
