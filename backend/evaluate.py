"""Evaluate the configured local extraction model against labelled fictional cases."""
import argparse
import json
import os
from pathlib import Path

from backend.knowledge import clean, model_extract, validate_claim

DEFAULT = Path(__file__).resolve().parent.parent / "data" / "evaluation" / "extraction.json"
FIELDS = ("person", "process", "environment", "role")


def key(claim):
    return tuple(clean(claim[field]).casefold() for field in FIELDS)


def coverage(claims, risk):
    people = {c[0] for c in claims if c[1] == clean(risk["process"]).casefold()
              and c[2] == clean(risk["environment"]).casefold() and c[3] == "performed"}
    return "unknown" if not people else "single_practitioner" if len(people) == 1 else "multiple_practitioners"


def evaluate(cases, extractor=model_extract):
    rows = []
    totals = {"expected": 0, "predicted": 0, "correct": 0, "invalid": 0, "risk_correct": 0}
    for case in cases:
        expected = {key(claim) for claim in case["claims"]}
        valid, invalid = set(), []
        for candidate in extractor(case["text"]):
            try:
                valid.add(key(validate_claim(candidate, case["text"])))
            except (ValueError, TypeError) as exc:
                invalid.append(str(exc))
        correct = len(expected & valid)
        risk = coverage(valid, case["risk"])
        rows.append({"name": case["name"], "expected": len(expected), "predicted": len(valid),
                     "correct": correct, "missing": [dict(zip(FIELDS, c)) for c in sorted(expected - valid)],
                     "extra": [dict(zip(FIELDS, c)) for c in sorted(valid - expected)], "invalid": invalid,
                     "risk_expected": case["risk"]["coverage"], "risk_predicted": risk})
        totals["expected"] += len(expected)
        totals["predicted"] += len(valid)
        totals["correct"] += correct
        totals["invalid"] += len(invalid)
        totals["risk_correct"] += risk == case["risk"]["coverage"]
    return {"model": os.getenv("EDI_OLLAMA_MODEL", "qwen3:8b"), "cases": len(cases),
            "matching": "exact case-insensitive person, process, environment, and role; quote must occur in the source",
            "totals": totals, "results": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DEFAULT)
    args = parser.parse_args()
    try:
        cases = json.loads(args.cases.read_text(encoding="utf-8"))
        report = evaluate(cases)
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        parser.exit(1, f"Evaluation failed: {exc}\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
