import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from backend import graph, knowledge, sources
from tests.index_helpers import index_for_test


class ClaimReviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.tmp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test", "EDI_AUTO_GRAPH_SYNC": "0"})
        self.env.start()
        sources.sessions.clear()
        self.reviewer = "Bearer " + sources.login(sources.Login(username="reviewer", password="test"))["token"]
        self.member = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]
        src = sources.ingest("Atlas", "test", "test.txt", b"Asha performed the production restore. Bao observed the production restore.")
        self.chunk_id = f'{src["source_id"]}:1:0'
        self.source_id = src["source_id"]
        knowledge.mark_critical("Atlas", knowledge.Critical(process="restore", environment="production"), self.reviewer)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_manual_evidence_review_history_rejection_and_graph(self):
        data = {"chunk_id": self.chunk_id, "person": "Asha", "process": "restore", "environment": "staging", "role": "performed", "quote": "Asha performed the production restore."}
        with self.assertRaises(HTTPException) as denied:
            knowledge.manual_claim("Atlas", knowledge.ManualClaim(**data), self.member)
        self.assertEqual(denied.exception.status_code, 403)
        added = knowledge.manual_claim("Atlas", knowledge.ManualClaim(**data), self.reviewer)
        existing = knowledge.claims("Atlas", self.member)[0]
        old_key = graph.claim_key(existing)
        self.assertEqual(knowledge.risks("Atlas", self.member)[0]["coverage"], "unknown")
        update = {k: data[k] for k in ("person", "process", "environment", "role", "quote")}
        update.update(environment="production", decision="accepted", expected_revision=1, comment="Correct environment")
        knowledge.review_claim("Atlas", added["id"], knowledge.ReviewClaim(**update), self.reviewer)
        self.assertEqual(knowledge.risks("Atlas", self.member)[0]["coverage"], "single_practitioner")
        with patch.object(graph, "read_keys", return_value={old_key}):
            view = graph.graph_view("Atlas", self.member)
            self.assertEqual((len(view["claims"]), view["pending_count"]), (0, 1))
        with self.assertRaises(HTTPException) as stale:
            knowledge.review_claim("Atlas", added["id"], knowledge.ReviewClaim(**update), self.reviewer)
        self.assertEqual(stale.exception.status_code, 409)
        update.update(decision="rejected", expected_revision=2, comment="Unsupported relationship")
        knowledge.review_claim("Atlas", added["id"], knowledge.ReviewClaim(**update), self.reviewer)
        self.assertEqual(knowledge.claims("Atlas", self.member), [])
        self.assertEqual(knowledge.risks("Atlas", self.member)[0]["coverage"], "unknown")
        self.assertEqual(knowledge.claims("Atlas", self.member, True)[0]["review_state"], "rejected")
        history = knowledge.claim_history("Atlas", added["id"], self.member)
        self.assertEqual([h["revision"] for h in history], [3, 2, 1])
        self.assertEqual(history[1]["before"]["environment"], "staging")
        self.assertEqual(history[1]["after"]["environment"], "production")
        with self.assertRaises(HTTPException) as foreign:
            knowledge.claim_history("Borealis", added["id"], self.member)
        self.assertEqual(foreign.exception.status_code, 403)

    def test_quote_must_be_from_active_project_chunk(self):
        data = {"chunk_id": self.chunk_id, "person": "Bao", "process": "restore", "environment": "production", "role": "observed", "quote": "An invented source quotation."}
        with self.assertRaises(HTTPException) as wrong_quote:
            knowledge.manual_claim("Atlas", knowledge.ManualClaim(**data), self.reviewer)
        self.assertEqual(wrong_quote.exception.status_code, 422)
        data["quote"] = "Bao observed the production restore."
        with self.assertRaises(HTTPException) as wrong_project:
            knowledge.manual_claim("Borealis", knowledge.ManualClaim(**data), self.reviewer)
        self.assertEqual(wrong_project.exception.status_code, 404)
        self.assertEqual(knowledge.source_chunks("Atlas", self.source_id, self.member)[0]["id"], self.chunk_id)
        sources.ingest("Atlas", "test", "test.txt", b"A replaced source passage.")
        index_for_test()
        with self.assertRaises(HTTPException) as stale:
            knowledge.manual_claim("Atlas", knowledge.ManualClaim(**data), self.reviewer)
        self.assertEqual(stale.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
