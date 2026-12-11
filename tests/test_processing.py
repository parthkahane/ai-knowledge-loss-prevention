import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from backend import knowledge, processing, sources


class ProcessingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.tmp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test"})
        self.env.start()
        sources.sessions.clear()
        self.auth = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]
        self.source = sources.ingest("Atlas", "a", "a.txt", b"Asha performed the production restore.")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def queue_without_thread(self):
        with patch.object(processing.threading, "Thread") as thread:
            response = processing.start_job("Atlas", self.auth)
            self.assertEqual(thread.call_count, 1)
        return response["job"]["id"]

    def test_idempotence_progress_and_access(self):
        job_id = self.queue_without_thread()
        with patch.object(processing.threading, "Thread") as thread:
            duplicate = processing.start_job("Atlas", self.auth)
            self.assertTrue(duplicate["already_running"])
            self.assertEqual(duplicate["job"]["id"], job_id)
            thread.assert_not_called()
        candidate = {"person": "Asha", "process": "restore", "environment": "production", "role": "performed", "quote": "Asha performed the production restore."}
        with patch.object(knowledge, "model_extract", return_value=[candidate]) as model, patch.object(processing.retrieval, "index_project", return_value={"indexed": 1}), patch.object(processing.graph, "synchronize", return_value=1):
            processing.run_job(job_id, "Atlas", self.auth)
            result = processing.latest_job("Atlas", self.auth)["job"]
            self.assertEqual((result["status"], result["completed_sources"], result["total_sources"]), ("completed", 1, 1))
            self.assertEqual(result["result"]["sources"][0]["status"], "extracted")
            next_job = self.queue_without_thread()
            processing.run_job(next_job, "Atlas", self.auth)
            result = processing.latest_job("Atlas", self.auth)["job"]
            self.assertEqual(result["result"]["sources"][0]["status"], "already_extracted")
            self.assertEqual(model.call_count, 1)
        with self.assertRaises(HTTPException) as denied:
            processing.latest_job("Borealis", self.auth)
        self.assertEqual(denied.exception.status_code, 403)

    def test_partial_failure_does_not_skip_independent_steps(self):
        job_id = self.queue_without_thread()
        with patch.object(knowledge, "extract", side_effect=HTTPException(503, "Model offline")), patch.object(processing.retrieval, "index_project", side_effect=RuntimeError("offline")), patch.object(processing.graph, "synchronize", return_value=0) as graph_sync:
            processing.run_job(job_id, "Atlas", self.auth)
        result = processing.latest_job("Atlas", self.auth)["job"]
        self.assertEqual(result["status"], "completed_with_errors")
        self.assertEqual(len(result["result"]["errors"]), 2)
        graph_sync.assert_called_once()
        self.assertEqual(result["result"]["sources"][0]["status"], "failed")

    def test_source_change_is_reported_and_restart_recovers(self):
        job_id = self.queue_without_thread()
        def replace(_project, _source, _auth):
            sources.ingest("Atlas", "a", "a.txt", b"Replacement source content.")
            return {"status": "already_extracted"}
        with patch.object(knowledge, "extract", side_effect=replace), patch.object(processing.retrieval, "index_project", return_value={"indexed": 1}), patch.object(processing.graph, "synchronize", return_value=0):
            processing.run_job(job_id, "Atlas", self.auth)
        result = processing.latest_job("Atlas", self.auth)["job"]
        self.assertEqual(result["status"], "completed_with_errors")
        self.assertTrue(any("Sources changed" in error for error in result["result"]["errors"]))
        self.queue_without_thread()
        with patch.object(processing, "INSTANCE_ID", "new-backend-process"), patch.object(processing, "owner_alive", return_value=False):
            self.assertEqual(processing.latest_job("Atlas", self.auth)["job"]["status"], "interrupted")
            next_job = self.queue_without_thread()
            self.assertEqual(processing.latest_job("Atlas", self.auth)["job"]["id"], next_job)

    def test_running_job_in_another_process_is_not_interrupted(self):
        job_id = self.queue_without_thread()
        with patch.object(processing, "INSTANCE_ID", "another-backend"), patch.object(processing, "owner_alive", return_value=True), patch.object(processing.threading, "Thread") as thread:
            current = processing.latest_job("Atlas", self.auth)["job"]
            self.assertEqual((current["id"], current["status"]), (job_id, "running"))
            self.assertTrue(processing.start_job("Atlas", self.auth)["already_running"])
            thread.assert_not_called()

    def test_manual_and_background_extraction_do_not_duplicate_model_calls(self):
        started, release = threading.Event(), threading.Event()
        candidate = {"person": "Asha", "process": "restore", "environment": "production", "role": "performed", "quote": "Asha performed the production restore."}
        outcomes = []
        def slow_extract(_text):
            started.set()
            if not release.wait(5):
                raise RuntimeError("test timed out")
            return [candidate]
        def first_call():
            outcomes.append(knowledge.extract("Atlas", self.source["source_id"], self.auth))
        with patch.object(knowledge, "model_extract", side_effect=slow_extract) as model:
            worker = threading.Thread(target=first_call)
            worker.start()
            try:
                self.assertTrue(started.wait(5))
                with self.assertRaises(HTTPException) as conflict:
                    knowledge.extract("Atlas", self.source["source_id"], self.auth)
                self.assertEqual(conflict.exception.status_code, 409)
            finally:
                release.set()
                worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(outcomes[0]["status"], "extracted")
            self.assertEqual(knowledge.extract("Atlas", self.source["source_id"], self.auth)["status"], "already_extracted")
            self.assertEqual(model.call_count, 1)

    def test_processing_indexes_replacement_before_extracting_it(self):
        sources.ingest("Atlas", "a", "a.txt", b"Bao performed the staging restore.")
        candidate = {"person": "Bao", "process": "restore", "environment": "staging", "role": "performed", "quote": "Bao performed the staging restore."}
        job_id = self.queue_without_thread()
        with patch.object(processing.retrieval, "embed", side_effect=lambda texts: [[0.1] for _ in texts]), \
             patch.object(processing.retrieval, "ensure_collection"), \
             patch.object(processing.retrieval, "qdrant"), \
             patch.object(knowledge, "model_extract", return_value=[candidate]), \
             patch.object(processing.graph, "synchronize", return_value=1):
            processing.run_job(job_id, "Atlas", self.auth)
        result = processing.latest_job("Atlas", self.auth)["job"]
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["result"]["sources"][0]["version"], 2)
        self.assertEqual(knowledge.claims("Atlas", self.auth)[0]["person"], "Bao")


if __name__ == "__main__":
    unittest.main()
