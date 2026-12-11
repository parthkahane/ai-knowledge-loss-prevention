import asyncio
import io
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from backend import graph, knowledge, processing, processing_queue, retrieval, sources


class UploadProcessingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.tmp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test", "EDI_AUTO_PROCESS_UPLOADS": "1"})
        self.env.start()
        sources.sessions.clear()
        self.auth = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def upload(self, filename, text, project="Atlas"):
        file = UploadFile(file=io.BytesIO(text.encode()), filename=filename)
        return asyncio.run(sources.upload(project, file, self.auth))

    def wait_jobs(self, count):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            with sources.database() as conn:
                processing.init(conn)
                rows = [dict(r) for r in conn.execute("SELECT * FROM processing_jobs ORDER BY created_at")]
                queue = conn.execute("SELECT * FROM processing_queue WHERE project='Atlas'").fetchone()
                if len(rows) >= count and all(r["status"] != "running" for r in rows) and queue and queue["requested_generation"] == queue["completed_generation"]:
                    return rows
            time.sleep(0.05)
        self.fail("Processing did not finish")

    def services(self):
        return (patch.object(retrieval, "embed", side_effect=lambda texts: [[0.1] for _ in texts]),
                patch.object(retrieval, "ensure_collection"), patch.object(retrieval, "qdrant"),
                patch.object(knowledge, "model_extract", return_value=[]), patch.object(graph, "synchronize", return_value=0))

    def test_upload_starts_processing_and_unchanged_does_not_repeat(self):
        a, b, c, d, e = self.services()
        with a, b, c, d, e:
            response = self.upload("first.txt", "Asha performed the production restore.")
            self.assertEqual(response["processing"], "queued")
            self.assertEqual(self.wait_jobs(1)[0]["status"], "completed")
            self.assertEqual(self.upload("first.txt", "Asha performed the production restore.")["processing"], "unchanged")
            with sources.database() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM processing_jobs").fetchone()[0], 1)
            with self.assertRaises(HTTPException) as denied:
                self.upload("private.txt", "Cannot access this project.", "Borealis")
            self.assertEqual(denied.exception.status_code, 403)
            self.assertFalse(any(key.startswith("internal-") for key in sources.sessions))

    def test_upload_during_running_job_gets_followup(self):
        started, release = threading.Event(), threading.Event()
        calls = []
        def embed(texts):
            calls.append(list(texts))
            if len(calls) == 1:
                started.set()
                if not release.wait(8):
                    raise RuntimeError("test timed out")
            return [[0.1] for _ in texts]
        with patch.object(retrieval, "embed", side_effect=embed), patch.object(retrieval, "ensure_collection"), \
             patch.object(retrieval, "qdrant"), patch.object(knowledge, "model_extract", return_value=[]), \
             patch.object(graph, "synchronize", return_value=0):
            try:
                self.upload("first.txt", "Asha performed the production restore.")
                self.assertTrue(started.wait(5))
                self.upload("second.txt", "Bao performed the staging restore.")
                self.assertTrue(processing.latest_job("Atlas", self.auth)["pending_followup"])
            finally:
                release.set()
            jobs = self.wait_jobs(2)
            self.assertEqual([job["request_generation"] for job in jobs], [1, 2])
            self.assertTrue(any("Bao performed" in text for batch in calls for text in batch))
            self.assertFalse(processing.latest_job("Atlas", self.auth)["pending_followup"])

    def test_failed_schedule_is_recovered_without_losing_upload(self):
        a, b, c, d, e = self.services()
        with a, b, c, d, e:
            with self.assertLogs("backend.sources", level="ERROR"), patch.object(processing, "start_queued", side_effect=RuntimeError("worker unavailable")):
                response = self.upload("first.txt", "Asha performed the production restore.")
            self.assertEqual(response["processing"], "needs_attention")
            self.assertEqual(len(sources.list_sources("Atlas", self.auth)), 1)
            self.assertTrue(processing.latest_job("Atlas", self.auth)["pending_followup"])
            processing.recover_queued()
            self.assertEqual(self.wait_jobs(1)[0]["status"], "completed")

    def test_failed_job_does_not_retry_forever(self):
        with patch.object(retrieval, "index_project", side_effect=RuntimeError("offline")), \
             patch.object(knowledge, "model_extract", return_value=[]), patch.object(graph, "synchronize", return_value=0):
            self.upload("first.txt", "Asha performed the production restore.")
            self.assertEqual(self.wait_jobs(1)[0]["status"], "completed_with_errors")
            processing.recover_queued()
            with sources.database() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM processing_jobs").fetchone()[0], 1)

    def test_restart_recovers_a_request_from_an_interrupted_worker(self):
        a, b, c, d, e = self.services()
        with a, b, c, d, e:
            sources.ingest("Atlas", "upload:first.txt", "first.txt", b"Asha performed the production restore.", auto_requested_by="atlas")
            with sources.database() as conn:
                processing.init(conn)
                conn.execute("""INSERT INTO processing_jobs(id,project,owner,requested_by,status,stage,completed_sources,total_sources,result_json,created_at,updated_at,request_generation)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", ("old", "Atlas", "123:old", "atlas", "running", "indexing", 0, 1, "{}", sources.timestamp(), sources.timestamp(), 1))
            with patch.object(processing, "owner_alive", return_value=False):
                processing.recover_queued()
                jobs = self.wait_jobs(2)
            self.assertEqual(jobs[0]["status"], "interrupted")
            self.assertEqual(jobs[1]["status"], "completed")

    def test_queue_failure_rolls_back_new_source(self):
        with patch.object(processing_queue, "request", side_effect=RuntimeError("queue unavailable")):
            with self.assertRaisesRegex(RuntimeError, "queue unavailable"):
                self.upload("first.txt", "Asha performed the production restore.")
        self.assertEqual(sources.list_sources("Atlas", self.auth), [])


if __name__ == "__main__":
    unittest.main()
