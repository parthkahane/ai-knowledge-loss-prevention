"""Opt-in graph-only background synchronization against disposable Neo4j."""
import os
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from backend import graph, knowledge, processing, retrieval, sources


@unittest.skipUnless(os.getenv("EDI_REAL_AUTO_GRAPH_TEST") == "1", "requires disposable Neo4j")
class RealAutoGraphSyncTest(unittest.TestCase):
    def test_review_and_source_removal_update_real_graph(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "EDI_SQLITE_PATH": directory + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test",
            "EDI_GRAPH_NAMESPACE": "auto_graph_test_" + uuid.uuid4().hex, "EDI_AUTO_GRAPH_SYNC": "1"}):
            namespace = os.environ["EDI_GRAPH_NAMESPACE"]
            self.addCleanup(graph.execute, [{"statement": "MATCH (n {namespace:$ns}) DETACH DELETE n", "parameters": {"ns": namespace}}])
            sources.sessions.clear()
            auth = "Bearer " + sources.login(sources.Login(username="reviewer", password="test"))["token"]
            source = sources.ingest("Atlas", "fixture", "fixture.txt", b"Asha performed the production restore. Bao observed the production restore.")
            chunk = f'{source["source_id"]}:1:0'
            def wait_queue():
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    state = processing.latest_job("Atlas", auth)
                    job = state["job"]
                    if job and job["status"] != "running" and not state["pending_followup"]:
                        self.assertEqual(job["status"], "completed", job["result"])
                        self.assertEqual(job["mode"], "graph")
                        return
                    time.sleep(0.2)
                self.fail("Automatic graph sync timed out")
            with patch.object(retrieval, "index_project", side_effect=AssertionError("unexpected embedding")), \
                 patch.object(knowledge, "model_extract", side_effect=AssertionError("unexpected model call")):
                first = knowledge.ManualClaim(chunk_id=chunk, person="Asha", process="restore", environment="production", role="performed", quote="Asha performed the production restore.")
                second = knowledge.ManualClaim(chunk_id=chunk, person="Bao", process="restore", environment="production", role="observed", quote="Bao observed the production restore.")
                knowledge.manual_claim("Atlas", first, auth)
                added = knowledge.manual_claim("Atlas", second, auth)
                wait_queue()
                self.assertEqual({c["role"] for c in graph.graph_view("Atlas", auth)["claims"]}, {"performed", "observed"})
                rejected = knowledge.ReviewClaim(person="Bao", process="restore", environment="production", role="observed", quote="Bao observed the production restore.", decision="rejected", expected_revision=1, comment="Fictional correction")
                knowledge.review_claim("Atlas", added["id"], rejected, auth)
                wait_queue()
                self.assertEqual([c["role"] for c in graph.graph_view("Atlas", auth)["claims"]], ["performed"])
                sources.delete_source("Atlas", source["source_id"], auth)
                wait_queue()
                self.assertEqual(graph.graph_view("Atlas", auth)["claims"], [])
                counts = graph.execute([{"statement": "MATCH (e:KLP_Evidence {namespace:$ns,project:'Atlas'}) RETURN e.active AS active, count(e) AS n", "parameters": {"ns": os.environ["EDI_GRAPH_NAMESPACE"]}}])
                self.assertEqual({row["row"][0]: row["row"][1] for row in counts[0]["data"]}, {False: 2})


if __name__ == "__main__":
    unittest.main()
