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

    def test_risk_badges_are_stable_and_unique_for_existing_and_new_risks(self):
        with sources.database() as conn:
            knowledge.init(conn)
            conn.execute("INSERT INTO critical_processes VALUES(?,?,?,?,?)", ("Atlas", "legacy restore", "production", "reviewer", sources.timestamp()))
        first = knowledge.risks("Atlas", self.reviewer)[0]
        knowledge.mark_critical("Atlas", knowledge.Critical(process="new restore", environment="production"), self.reviewer)
        knowledge.mark_critical("Atlas", knowledge.Critical(process="new restore", environment="production"), self.reviewer)
        result = {r["process"]: r["badge_id"] for r in knowledge.risks("Atlas", self.reviewer)}
        self.assertEqual(result["legacy restore"], first["badge_id"])
        self.assertNotEqual(result["legacy restore"], result["new restore"])
        self.assertEqual(result, {r["process"]: r["badge_id"] for r in knowledge.risks("Atlas", self.reviewer)})
        knowledge.mark_critical("Borealis", knowledge.Critical(process="new restore", environment="production"), self.reviewer)
        self.assertNotIn(knowledge.risks("Borealis", self.reviewer)[0]["badge_id"], result.values())

    def test_team_is_not_an_individual_person(self):
        text = "The team performed the production restore."
        claim = {"person": "The team", "process": "restore", "environment": "production", "role": "performed", "quote": text}
        with self.assertRaises(ValueError):
            knowledge.validate_claim(claim, text)

    def test_split_names_are_not_extracted_from_old_or_new_passages(self):
        text = "a " * 597 + "Surabhi performed a restore in production."
        source = sources.ingest("Atlas", "split", "split.txt", text.encode())
        with sources.database() as conn:
            chunks = [dict(row) for row in conn.execute("SELECT * FROM chunks WHERE source_id=? ORDER BY position", (source["source_id"],))]
        self.assertEqual("".join(chunk["text"] for chunk in chunks), text)
        self.assertTrue(any("Surabhi" in chunk["text"] for chunk in chunks))
        old = [{"text": "A performer was Surabh"}, {"text": "i, who restored the database."}]
        self.assertEqual([part["text"] for part in knowledge.complete_word_passages(old)],
                         ["A performer was ", ", who restored the database."])
        claim = {"person": "Surabh", "process": "restore", "environment": "production",
                 "role": "performed", "quote": "Surabhi performed a restore in production."}
        with self.assertRaises(ValueError):
            knowledge.validate_claim(claim, claim["quote"])


if __name__ == "__main__":
    unittest.main()

