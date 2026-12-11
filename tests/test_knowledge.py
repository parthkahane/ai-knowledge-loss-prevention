import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from backend import knowledge, sources
from tests.index_helpers import index_for_test


class KnowledgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.tmp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test"})
        self.env.start()
        sources.sessions.clear()
        self.reviewer = "Bearer " + sources.login(sources.Login(username="reviewer", password="test"))["token"]
        self.member = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_distinct_roles_environment_and_retirement(self):
        text = "Asha performed a production restore. Bao observed the production restore. Chen performed a staging restore."
        src = sources.ingest("Atlas", "new", "new.txt", text.encode())
        candidates = [
            {"person": "Asha", "process": "restore", "environment": "production", "role": "performed", "quote": "Asha performed a production restore."},
            {"person": "Bao", "process": "restore", "environment": "production", "role": "observed", "quote": "Bao observed the production restore."},
            {"person": "Chen", "process": "restore", "environment": "staging", "role": "performed", "quote": "Chen performed a staging restore."},
            {"person": "D", "process": "restore", "environment": "production", "role": "performed", "quote": "invented quotation"}]
        with patch.object(knowledge, "model_extract", return_value=candidates) as model:
            result = knowledge.extract("Atlas", src["source_id"], self.member)
            self.assertEqual((result["accepted"], len(result["rejected"])), (3, 1))
            self.assertEqual(knowledge.extract("Atlas", src["source_id"], self.member)["status"], "already_extracted")
            self.assertEqual(model.call_count, 1)
        with self.assertRaises(HTTPException):
            knowledge.mark_critical("Atlas", knowledge.Critical(process="restore", environment="production"), self.member)
        knowledge.mark_critical("Atlas", knowledge.Critical(process="restore", environment="production"), self.reviewer)
        risk = knowledge.risks("Atlas", self.member)[0]
        self.assertEqual((risk["coverage"], risk["practitioner_count"]), ("single_practitioner", 1))
        self.assertEqual(len(risk["evidence"]), 2)
        sources.ingest("Atlas", "new", "new.txt", b"Replacement text")
        self.assertEqual(len(knowledge.claims("Atlas", self.member)), 3)
        index_for_test()
        self.assertEqual(knowledge.claims("Atlas", self.member), [])
        self.assertEqual(knowledge.risks("Atlas", self.member)[0]["coverage"], "unknown")

    def test_empty_extraction_is_not_repeated(self):
        src = sources.ingest("Atlas", "x", "x.txt", b"No claims are present.")
        with patch.object(knowledge, "model_extract", return_value=[]) as model:
            knowledge.extract("Atlas", src["source_id"], self.member)
            knowledge.extract("Atlas", src["source_id"], self.member)
            self.assertEqual(model.call_count, 1)

    def test_team_is_not_an_individual_person(self):
        text = "The team performed the production restore."
        claim = {"person": "The team", "process": "restore", "environment": "production", "role": "performed", "quote": text}
        with self.assertRaises(ValueError):
            knowledge.validate_claim(claim, text)


if __name__ == "__main__":
    unittest.main()
