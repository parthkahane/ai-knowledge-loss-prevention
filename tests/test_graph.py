import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from backend import graph, knowledge, sources


class GraphTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.tmp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test", "EDI_AUTO_GRAPH_SYNC": "0"})
        self.env.start()
        sources.sessions.clear()
        self.auth = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def create_claim(self, name, text, role):
        src = sources.ingest("Atlas", name, name, text.encode())
        candidate = {"person": "Asha", "process": "restore", "environment": "production", "role": role, "quote": text}
        with patch.object(knowledge, "model_extract", return_value=[candidate]):
            knowledge.extract("Atlas", src["source_id"], self.auth)
        return src

    def test_active_claim_filter_and_project_access(self):
        a = self.create_claim("a.txt", "Asha performed the production restore.", "performed")
        self.create_claim("b.txt", "Asha observed the production restore.", "observed")
        all_claims = knowledge.claims("Atlas", self.auth)
        keys = {graph.claim_key(c) for c in all_claims}
        with patch.object(graph, "read_keys", return_value=keys):
            self.assertEqual(len(graph.graph_view("Atlas", self.auth)["claims"]), 2)
            with self.assertRaises(HTTPException) as exc:
                graph.graph_view("Borealis", self.auth)
            self.assertEqual(exc.exception.status_code, 403)
            sources.delete_source("Atlas", a["source_id"], self.auth)
            remaining = graph.graph_view("Atlas", self.auth)["claims"]
            self.assertEqual([c["role"] for c in remaining], ["observed"])

    def test_no_unauthenticated_remote_graph(self):
        with patch.dict(os.environ, {"EDI_NEO4J_URL": "http://example.com:7474", "EDI_NEO4J_AUTH_DISABLED": "1"}):
            with self.assertRaises(RuntimeError):
                graph.execute([])

    def test_graph_offline_error(self):
        with patch.object(graph, "read_keys", side_effect=RuntimeError("offline")):
            with self.assertRaises(HTTPException) as exc:
                graph.graph_view("Atlas", self.auth)
            self.assertEqual(exc.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
