import io
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import uvicorn
from fastapi import HTTPException
from backend import auto_watcher, graph, import_folder, knowledge, main, retrieval, sources
from backend.instance import database_id, workspace_id


class AutoWatcherTest(unittest.TestCase):
    def test_verifies_database_and_reuses_session(self):
        watcher = auto_watcher.AutoProcessor("Atlas", "test")
        health = {"status": "ok", "service": "knowledge-lens-api", "workspace": workspace_id()}
        identity = {"workspace": workspace_id(), "database": database_id()}
        with patch.object(auto_watcher, "request", side_effect=[health, {"token": "abc"}, identity, health, identity]) as request:
            watcher.verify()
            watcher.verify()
            self.assertEqual(request.call_count, 5)
        with patch.object(auto_watcher, "request", side_effect=[health, {"workspace": workspace_id(), "database": "different"}]):
            with self.assertRaisesRegex(auto_watcher.WatcherError, "different SQLite"):
                watcher.verify()

    def test_reauthenticates_after_backend_restart(self):
        watcher = auto_watcher.AutoProcessor("Atlas", "test")
        watcher.token = "expired"
        health = {"status": "ok", "service": "knowledge-lens-api", "workspace": workspace_id()}
        identity = {"workspace": workspace_id(), "database": database_id()}
        expired = auto_watcher.WatcherError("expired", 401)
        with patch.object(auto_watcher, "request", side_effect=[health, expired, {"token": "new"}, identity]):
            watcher.verify()
        self.assertEqual(watcher.token, "new")

    def test_change_during_running_job_gets_followup(self):
        watcher = auto_watcher.AutoProcessor("Atlas", "test")
        watcher.token = "abc"
        scan = {"created": 1, "updated": 0, "deleted": 0}
        with patch.object(auto_watcher, "request", return_value={"job": {"id": "a"}, "already_running": True}):
            self.assertEqual(watcher.after_scan(scan)["processing"], "waiting_for_running_job")
            self.assertTrue(watcher.dirty)
        with patch.object(auto_watcher, "request", return_value={"job": {"id": "b"}, "already_running": False}):
            self.assertEqual(watcher.after_scan({"created": 0, "updated": 0, "deleted": 0})["processing"], "started")
            self.assertFalse(watcher.dirty)
        completed = {"job": {"id": "b", "status": "completed_with_errors", "result": {"errors": ["offline"]}}}
        with patch.object(auto_watcher, "request", return_value=completed) as request:
            info = watcher.after_scan({"created": 0, "updated": 0, "deleted": 0})
            self.assertEqual(info["previous_job"]["status"], "completed_with_errors")
            self.assertEqual(request.call_count, 1)  # A persistent service error is not retried endlessly.

    def test_mismatch_does_not_import(self):
        argv = ["watch", "--project", "Atlas", "--watch", "--process"]
        with patch.dict(os.environ, {"EDI_DEMO_PASSWORD": "test"}), patch.object(sys, "argv", ["import_folder"] + argv), \
             patch.object(auto_watcher.AutoProcessor, "verify", side_effect=auto_watcher.WatcherError("different database")), \
             patch.object(import_folder, "sync_folder") as scan, patch.object(import_folder.time, "sleep", side_effect=KeyboardInterrupt), \
             redirect_stdout(io.StringIO()):
            self.assertEqual(import_folder.main(), 0)
            scan.assert_not_called()

    def test_identity_requires_project_access(self):
        sources.sessions["watcher-test"] = "borealis"
        try:
            with self.assertRaises(HTTPException) as denied:
                main.watcher_identity("Atlas", "Bearer watcher-test")
            self.assertEqual(denied.exception.status_code, 403)
        finally:
            sources.sessions.pop("watcher-test", None)

    def test_local_http_watcher_processes_a_new_file_and_an_edit(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary) / "watch"
            folder.mkdir()
            path = folder / "note.txt"
            path.write_text("Asha performed the production restore.", encoding="utf-8")
            env = {"EDI_SQLITE_PATH": str(Path(temporary) / "test.sqlite3"), "EDI_DEMO_PASSWORD": "test"}
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            config = uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="error")
            server = uvicorn.Server(config)
            with patch.dict(os.environ, env), patch.object(knowledge, "model_extract", return_value=[]), \
                 patch.object(retrieval, "embed", side_effect=lambda texts: [[0.1] for _ in texts]), \
                 patch.object(retrieval, "ensure_collection"), patch.object(retrieval, "qdrant"), \
                 patch.object(graph, "synchronize", return_value=0):
                thread = threading.Thread(target=server.run, daemon=True)
                thread.start()
                deadline = time.monotonic() + 10
                while not server.started and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(server.started)
                proc = subprocess.Popen([sys.executable, "-m", "backend.import_folder", "--project", "Atlas", str(folder),
                                         "--watch", "--process", "--interval", "1", "--backend-port", str(port)],
                                        env={**os.environ, **env}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                try:
                    def wait_for_version(version):
                        deadline = time.monotonic() + 15
                        while time.monotonic() < deadline:
                            with sources.database() as conn:
                                rows = conn.execute("SELECT id,active_version,pending_version FROM sources WHERE project='Atlas'").fetchall()
                                if rows and rows[0]["active_version"] == version and rows[0]["pending_version"] is None:
                                    knowledge.init(conn)
                                    if conn.execute("SELECT 1 FROM extraction_runs WHERE source_id=? AND version=?", (rows[0]["id"], version)).fetchone():
                                        return
                            time.sleep(0.1)
                        self.fail(f"Version {version} was not processed")
                    wait_for_version(1)
                    path.write_text("Bao performed the staging restore.", encoding="utf-8")
                    wait_for_version(2)
                finally:
                    proc.send_signal(signal.SIGINT)
                    stdout, stderr = proc.communicate(timeout=8)
                    server.should_exit = True
                    thread.join(8)
                self.assertEqual(proc.returncode, 0, (stdout, stderr))
                self.assertIn('"processing": "started"', stdout)


if __name__ == "__main__":
    unittest.main()
