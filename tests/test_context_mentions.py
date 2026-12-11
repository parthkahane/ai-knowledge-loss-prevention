import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from backend import context_mentions, graph, knowledge, sources
from tests.index_helpers import index_for_test


class ContextMentionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.tmp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test", "EDI_AUTO_GRAPH_SYNC": "0"})
        self.env.start()
        sources.sessions.clear()
        self.reviewer = "Bearer " + sources.login(sources.Login(username="reviewer", password="test"))["token"]
        self.member = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]
        self.text = "The Platform department uses Redis. Asha performed a staging restore."
        self.source = sources.ingest("Atlas", "topic", "topic.txt", self.text.encode())
        self.claim = {"person": "Asha", "process": "restore", "environment": "staging", "role": "performed", "quote": "Asha performed a staging restore."}
        self.topic = {"category": "technology", "name": "Redis", "quote": "The Platform department uses Redis."}

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_extraction_validates_spans_and_filters_active_graph(self):
        invalid = {"category": "technology", "name": "Redis", "quote": "Imaginary Redis quote."}
        with patch.object(knowledge, "model_extract", return_value=knowledge.ExtractedClaims([self.claim], [self.topic, invalid])):
            result = knowledge.extract("Atlas", self.source["source_id"], self.member)
        self.assertEqual((result["accepted"], result["context_accepted"], len(result["context_rejected"])), (1, 1, 1))
        item = context_mentions.active("Atlas")[0]
        with patch.object(graph, "read_keys", return_value=set()), patch.object(graph, "read_context_keys", return_value=set()):
            self.assertEqual(graph.graph_view("Atlas", self.member)["context_pending_count"], 1)
        with patch.object(graph, "read_keys", return_value=set()), patch.object(graph, "read_context_keys", return_value={context_mentions.mention_key(item)}):
            self.assertEqual(graph.graph_view("Atlas", self.member)["context_mentions"][0]["name"], "Redis")
            with self.assertRaises(HTTPException) as denied:
                graph.graph_view("Borealis", self.member)
            self.assertEqual(denied.exception.status_code, 403)
        sources.ingest("Atlas", "topic", "topic.txt", b"A replacement source without this mention.")
        index_for_test()
        self.assertEqual(context_mentions.active("Atlas"), [])

    def test_backfill_and_review_permissions(self):
        with patch.object(knowledge, "model_extract", return_value=[self.claim]):
            knowledge.extract("Atlas", self.source["source_id"], self.member)
        with patch.object(knowledge, "model_extract", return_value=knowledge.ExtractedClaims([], [self.topic])) as model:
            self.assertEqual(context_mentions.extract_context("Atlas", self.source["source_id"], self.member)["accepted"], 1)
            self.assertEqual(context_mentions.extract_context("Atlas", self.source["source_id"], self.member)["status"], "already_extracted")
            self.assertEqual(model.call_count, 1)
        self.assertEqual(len(knowledge.claims("Atlas", self.member)), 1)
        item = context_mentions.active("Atlas")[0]
        with self.assertRaises(HTTPException) as denied:
            context_mentions.review_mention("Atlas", item["id"], context_mentions.Review(decision="accepted", expected_revision=0), self.member)
        self.assertEqual(denied.exception.status_code, 403)
        with self.assertRaises(HTTPException):
            context_mentions.review_mention("Atlas", item["id"], context_mentions.Review(decision="rejected", expected_revision=0), self.reviewer)
        context_mentions.review_mention("Atlas", item["id"], context_mentions.Review(decision="rejected", expected_revision=0, comment="Incorrect"), self.reviewer)
        self.assertEqual(context_mentions.active("Atlas"), [])
        self.assertEqual(context_mentions.mention_history("Atlas", item["id"], self.reviewer)[0]["comment"], "Incorrect")
        with self.assertRaises(HTTPException) as conflict:
            context_mentions.review_mention("Atlas", item["id"], context_mentions.Review(decision="accepted", expected_revision=0), self.reviewer)
        self.assertEqual(conflict.exception.status_code, 409)
