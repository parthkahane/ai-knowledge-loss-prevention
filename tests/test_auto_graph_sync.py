import asyncio
import io
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi import UploadFile
from backend import graph, knowledge, processing, processing_queue, retrieval, sources


class AutoGraphSyncTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.temp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test", "EDI_AUTO_GRAPH_SYNC": "1", "EDI_AUTO_PROCESS_UPLOADS": "1"})
        self.env.start()
        sources.sessions.clear()
        self.auth = "Bearer " + sources.login(sources.Login(username="reviewer", password="test"))["token"]
        self.src = sources.ingest("Atlas", "fixture", "fixture.txt", b"Asha performed the production restore. Bao observed the production restore.")
        self.data = {"chunk_id": f'{self.src["source_id"]}:1:0', "person": "Asha", "process": "restore", "environment": "production", "role": "performed", "quote": "Asha performed the production restore."}

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def wait_jobs(self, count):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            with sources.database() as conn:
                processing.init(conn)
                jobs = [dict(row) for row in conn.execute("SELECT * FROM processing_jobs ORDER BY created_at")]
                queue = conn.execute("SELECT * FROM processing_queue WHERE project='Atlas'").fetchone()
                if len(jobs) >= count and all(job["status"] != "running" for job in jobs) and queue and queue["requested_generation"] == queue["completed_generation"]:
                    return jobs
            time.sleep(0.05)
        self.fail("Graph processing did not finish")

    def upload(self):
        file = UploadFile(file=io.BytesIO(b"Mira performed the staging restore."), filename="new.txt")
        return asyncio.run(sources.upload("Atlas", file, self.auth))

    def test_review_and_deletion_sync_without_reembedding(self):
        snapshots = []
        def sync(_project, evidence):
            snapshots.append([(c["person"], c["role"]) for c in evidence])
            return len(evidence)
        with patch.object(graph, "synchronize", side_effect=sync), \
             patch.object(retrieval, "index_project", side_effect=AssertionError("unexpected indexing")), \
             patch.object(knowledge, "model_extract", side_effect=AssertionError("unexpected model call")):
            added = knowledge.manual_claim("Atlas", knowledge.ManualClaim(**self.data), self.auth)
            self.assertEqual(added["graph_update"], "queued")
            self.assertEqual(self.wait_jobs(1)[-1]["mode"], "graph")
            self.assertEqual(snapshots[-1], [("Asha", "performed")])
            review = {k: self.data[k] for k in ("person", "process", "environment", "role", "quote")}
            review.update(decision="rejected", expected_revision=1, comment="Incorrect attribution")
            self.assertEqual(knowledge.review_claim("Atlas", added["id"], knowledge.ReviewClaim(**review), self.auth)["graph_update"], "queued")
            self.assertEqual(self.wait_jobs(2)[-1]["mode"], "graph")
            self.assertEqual(snapshots[-1], [])
            self.assertEqual(sources.delete_source("Atlas", self.src["source_id"], self.auth)["graph_update"], "queued")
            self.assertEqual(self.wait_jobs(3)[-1]["mode"], "graph")

    def test_review_during_full_job_runs_graph_followup(self):
        claim = knowledge._manual_claim("Atlas", knowledge.ManualClaim(**self.data), self.auth, schedule=False)
        entered, release = threading.Event(), threading.Event()
        embeddings = []
        def embed(texts):
            embeddings.append(list(texts))
            entered.set()
            if not release.wait(8):
                raise RuntimeError("test timed out")
            return [[0.1] for _ in texts]
        with patch.object(retrieval, "embed", side_effect=embed), patch.object(retrieval, "ensure_collection"), \
             patch.object(retrieval, "qdrant"), patch.object(knowledge, "model_extract", return_value=[]), \
             patch.object(graph, "synchronize", side_effect=lambda _p, evidence: len(evidence)):
            try:
                self.upload()
                self.assertTrue(entered.wait(5))
                review = {k: self.data[k] for k in ("person", "process", "environment", "role", "quote")}
                review.update(decision="rejected", expected_revision=1, comment="Incorrect attribution")
                knowledge.review_claim("Atlas", claim["id"], knowledge.ReviewClaim(**review), self.auth)
                self.assertTrue(processing.latest_job("Atlas", self.auth)["pending_followup"])
            finally:
                release.set()
            jobs = self.wait_jobs(2)
            self.assertEqual([j["mode"] for j in jobs], ["full", "graph"])
            self.assertEqual(len(embeddings), 1)

    def test_upload_during_graph_job_runs_full_followup(self):
        entered, release = threading.Event(), threading.Event()
        def sync(_project, evidence):
            if not entered.is_set():
                entered.set()
                if not release.wait(8):
                    raise RuntimeError("test timed out")
            return len(evidence)
        with patch.object(graph, "synchronize", side_effect=sync), \
             patch.object(retrieval, "embed", side_effect=lambda texts: [[0.1] for _ in texts]), \
             patch.object(retrieval, "ensure_collection"), patch.object(retrieval, "qdrant"), \
             patch.object(knowledge, "model_extract", return_value=[]):
            try:
                knowledge.manual_claim("Atlas", knowledge.ManualClaim(**self.data), self.auth)
                self.assertTrue(entered.wait(5))
                self.upload()
                self.assertTrue(processing.latest_job("Atlas", self.auth)["pending_followup"])
            finally:
                release.set()
            self.assertEqual([j["mode"] for j in self.wait_jobs(2)], ["graph", "full"])

    def test_dispatch_failure_keeps_change_and_request(self):
        with self.assertLogs("backend.processing_queue", level="ERROR"), patch.object(processing, "start_queued", side_effect=RuntimeError("unavailable")):
            result = knowledge.manual_claim("Atlas", knowledge.ManualClaim(**self.data), self.auth)
        self.assertEqual(result["graph_update"], "needs_attention")
        self.assertEqual(len(knowledge.claims("Atlas", self.auth)), 1)
        self.assertTrue(processing.latest_job("Atlas", self.auth)["pending_followup"])
        with patch.object(graph, "synchronize", return_value=1):
            processing.recover_queued()
            self.assertEqual(self.wait_jobs(1)[-1]["status"], "completed")

    def test_legacy_pending_upload_remains_full_after_migration(self):
        with sources.database() as conn:
            conn.execute("CREATE TABLE processing_queue(project TEXT PRIMARY KEY, requested_generation INTEGER NOT NULL, completed_generation INTEGER NOT NULL, requested_by TEXT NOT NULL, updated_at TEXT NOT NULL)")
            conn.execute("INSERT INTO processing_queue VALUES(?,?,?,?,?)", ("Atlas", 3, 2, "reviewer", sources.timestamp()))
            processing_queue.init(conn)
            self.assertEqual(conn.execute("SELECT full_generation FROM processing_queue WHERE project='Atlas'").fetchone()[0], 3)


if __name__ == "__main__":
    unittest.main()
