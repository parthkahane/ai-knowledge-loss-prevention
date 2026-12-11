import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import demo, knowledge, sources


class ExamDemoTest(unittest.TestCase):
    def test_new_runs_are_isolated_and_have_reviewed_fictional_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary) / "demos"
            original = str(Path(temporary) / "existing.sqlite3")
            with patch.dict(os.environ, {"EDI_SQLITE_PATH": original}):
                first = demo.create_demo(base)
                second = demo.create_demo(base)
                self.assertEqual(os.environ["EDI_SQLITE_PATH"], original)
                self.assertFalse(Path(original).exists())
                self.assertNotEqual(first, second)
                self.assertNotEqual(demo.validate_demo(first, base)["EDI_QDRANT_COLLECTION"], demo.validate_demo(second, base)["EDI_QDRANT_COLLECTION"])
                with patch.dict(os.environ, {"EDI_SQLITE_PATH": demo.settings(first, base)["EDI_SQLITE_PATH"]}):
                    sources.sessions["demo-test"] = "reviewer"
                    try:
                        auth = "Bearer demo-test"
                        self.assertEqual(len(sources.list_sources("Atlas", auth)), 3)
                        claims = knowledge.claims("Atlas", auth)
                        self.assertEqual(len(claims), 5)
                        self.assertTrue(all(c["review_state"] == "accepted" for c in claims))
                        risk = knowledge.risks("Atlas", auth)[0]
                        self.assertEqual((risk["coverage"], risk["practitioner_count"], risk["documentation_status"]), ("single_practitioner", 1, "missing_approved_runbook"))
                        self.assertTrue(all(knowledge.extract("Atlas", s["id"], auth)["status"] == "already_extracted" for s in sources.list_sources("Atlas", auth)))
                    finally:
                        sources.sessions.pop("demo-test", None)

    def test_rejects_invalid_or_incomplete_workspace(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(ValueError):
                demo.validate_demo("../another", Path(temporary))
            identifier = "a" * 32
            (Path(temporary) / identifier).mkdir()
            with self.assertRaises(FileNotFoundError):
                demo.validate_demo(identifier, Path(temporary))

    def test_reset_creates_a_new_workspace_without_deleting_existing_data(self):
        identifier = "a" * 32
        with patch.object(sys, "argv", ["demo", "reset"]), patch.object(demo, "port_in_use", return_value=False), \
             patch.object(demo, "create_demo", return_value=identifier) as create, \
             patch.object(demo, "validate_demo", return_value={}), \
             patch.object(demo.os, "execv", side_effect=RuntimeError("launch intercepted")):
            with self.assertRaisesRegex(RuntimeError, "launch intercepted"):
                demo.main()
            create.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
