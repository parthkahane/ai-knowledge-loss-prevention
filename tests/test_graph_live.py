"""Opt-in integration check against a disposable Neo4j instance."""
import os
import tempfile
import unittest
import uuid
from unittest.mock import patch

from backend import graph, knowledge, sources


@unittest.skipUnless(os.getenv("EDI_REAL_GRAPH_TEST") == "1", "requires disposable Neo4j")
class RealGraphTest(unittest.TestCase):
    def test_write_read_and_retire_evidence(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"EDI_SQLITE_PATH": directory + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test", "EDI_GRAPH_NAMESPACE": "test_" + uuid.uuid4().hex, "EDI_AUTO_GRAPH_SYNC": "0"}):
            namespace = os.environ["EDI_GRAPH_NAMESPACE"]
            self.addCleanup(graph.execute, [{"statement": "MATCH (n {namespace:$ns}) DETACH DELETE n", "parameters": {"ns": namespace}}])
            sources.sessions.clear()
            token = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]
            for filename, text, role in [("a.txt", "Asha performed the production restore.", "performed"), ("b.txt", "Asha observed the production restore.", "observed")]:
                src = sources.ingest("Atlas", filename, filename, text.encode())
                candidate = {"person": "Asha", "process": "restore", "environment": "production", "role": role, "quote": text}
                with patch.object(knowledge, "model_extract", return_value=[candidate]):
                    knowledge.extract("Atlas", src["source_id"], token)
                if filename == "a.txt":
                    first_id = src["source_id"]
            self.assertEqual(graph.sync_graph("Atlas", token)["claims"], 2)
            self.assertEqual({c["role"] for c in graph.graph_view("Atlas", token)["claims"]}, {"performed", "observed"})
            sources.delete_source("Atlas", first_id, token)
            self.assertEqual([c["role"] for c in graph.graph_view("Atlas", token)["claims"]], ["observed"])
            self.assertEqual(graph.sync_graph("Atlas", token)["claims"], 1)
            results = graph.execute([{"statement": "MATCH (e:KLP_Evidence {namespace:$ns,project:'Atlas'}) RETURN e.active AS active, count(e) AS n", "parameters": {"ns": os.environ["EDI_GRAPH_NAMESPACE"]}}])
            counts = {row["row"][0]: row["row"][1] for row in results[0]["data"]}
            self.assertEqual(counts, {True: 1, False: 1})
            print("Neo4j evidence:", counts)
