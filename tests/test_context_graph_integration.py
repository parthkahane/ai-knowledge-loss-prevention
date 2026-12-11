"""Opt-in Neo4j integration check; deletes only its own random namespace."""
import os
import tempfile
import unittest
import uuid
from unittest.mock import patch

from backend import context_mentions, graph, knowledge, sources


@unittest.skipUnless(os.getenv("EDI_TEST_NEO4J") == "1", "set EDI_TEST_NEO4J=1 for real Neo4j")
class ContextGraphIntegration(unittest.TestCase):
    def test_real_neo4j_projection_and_retirement(self):
        namespace = "edi_test_" + uuid.uuid4().hex
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"EDI_SQLITE_PATH": tmp + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test", "EDI_AUTO_GRAPH_SYNC": "0", "EDI_GRAPH_NAMESPACE": namespace}):
            sources.sessions.clear()
            auth = "Bearer " + sources.login(sources.Login(username="reviewer", password="test"))["token"]
            text = "Atlas project: Platform department uses Redis. The team decided to document recovery."
            src = sources.ingest("Atlas", "test", "test.txt", text.encode())
            categories = [("project", "Atlas"), ("department", "Platform"), ("technology", "Redis"), ("decision", "decided to document recovery")]
            mentions = [{"category": c, "name": n, "quote": text} for c, n in categories]
            try:
                with patch.object(knowledge, "model_extract", return_value=knowledge.ExtractedClaims([], mentions)):
                    knowledge.extract("Atlas", src["source_id"], auth)
                graph.sync_project("Atlas", auth)
                found = graph.graph_view("Atlas", auth)["context_mentions"]
                self.assertEqual({m["category"] for m in found}, {c for c, _ in categories})
                target = found[0]
                context_mentions.review_mention("Atlas", target["id"], context_mentions.Review(decision="rejected", expected_revision=0, comment="Test retirement"), auth)
                graph.sync_project("Atlas", auth)
                self.assertEqual(len(graph.graph_view("Atlas", auth)["context_mentions"]), 3)
                result = graph.execute([{"statement": "MATCH (e:KLP_ContextEvidence {namespace:$ns,project:'Atlas'}) RETURN count(e) AS total, sum(CASE WHEN e.active THEN 1 ELSE 0 END) AS active", "parameters": {"ns": namespace}}])
                self.assertEqual(result[0]["data"][0]["row"], [4, 3])
            finally:
                graph.execute([{"statement": "MATCH (n {namespace:$ns}) DETACH DELETE n", "parameters": {"ns": namespace}}])
