import unittest
from backend import evaluate_retrieval


class RetrievalEvaluationTest(unittest.TestCase):
    def test_counts_top_one_and_top_three_separately(self):
        cases = [{"question":"q1","expected_filename":"a.txt"},{"question":"q2","expected_filename":"b.txt"},{"question":"q3","expected_filename":"c.txt"}]
        results = {"q1":[{"filename":"a.txt"}], "q2":[{"filename":"x.txt"},{"filename":"b.txt"}], "q3":[]}
        report = evaluate_retrieval.evaluate(cases, lambda question: results[question])
        self.assertEqual((report["queries"], report["top1_correct"], report["top3_correct"]), (3, 1, 2))


if __name__ == "__main__":
    unittest.main()
