import unittest

from backend import evaluate


class EvaluationTest(unittest.TestCase):
    def test_counts_missing_extra_and_invalid_claims(self):
        cases = [{"name": "example", "text": "Asha performed the production restore.",
                  "claims": [{"person": "Asha", "process": "restore", "environment": "production", "role": "performed"}],
                  "risk": {"process": "restore", "environment": "production", "coverage": "single_practitioner"}}]
        report = evaluate.evaluate(cases, lambda _: [
            {"person": "Asha", "process": "restore", "environment": "production", "role": "performed", "quote": "Asha performed the production restore."},
            {"person": "Bao", "process": "restore", "environment": "production", "role": "performed", "quote": "not in source"},
        ])
        self.assertEqual(report["totals"], {"expected": 1, "predicted": 1, "correct": 1, "invalid": 1, "risk_correct": 1})


if __name__ == "__main__":
    unittest.main()
