"""Opt-in end-to-end watcher check with isolated Neo4j, Qdrant and Ollama."""
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import uvicorn
from backend import graph, knowledge, main, processing, retrieval, sources


@unittest.skipUnless(os.getenv("EDI_REAL_WATCHER_TEST") == "1", "requires isolated Qdrant, Neo4j and Ollama")
class RealAutoWatcherTest(unittest.TestCase):
    def test_watcher_processes_new_and_updated_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary) / "watch"
            folder.mkdir()
            file = folder / "recovery.txt"
            file.write_text("Mira performed the staging cache recovery.", encoding="utf-8")
            env = {"EDI_SQLITE_PATH": str(Path(temporary) / "test.sqlite3"), "EDI_DEMO_PASSWORD": "test"}
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="error"))
            with patch.dict(os.environ, env):
                thread = threading.Thread(target=server.run, daemon=True)
                thread.start()
                deadline = time.monotonic() + 10
                while not server.started and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(server.started)
                proc = subprocess.Popen([sys.executable, "-m", "backend.import_folder", "--project", "Atlas", str(folder),
                                         "--watch", "--process", "--interval", "2", "--backend-port", str(port)],
                                        env={**os.environ, **env}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                sources.sessions["real-watcher-test"] = "reviewer"
                auth = "Bearer real-watcher-test"
                try:
                    def wait_for(version):
                        deadline = time.monotonic() + 240
                        while time.monotonic() < deadline:
                            with sources.database() as conn:
                                row = conn.execute("SELECT id,active_version,pending_version FROM sources WHERE project='Atlas'").fetchone()
                            if row and row["active_version"] == version and row["pending_version"] is None:
                                job = processing.latest_job("Atlas", auth)["job"]
                                if job and job["status"] != "running":
                                    self.assertEqual(job["status"], "completed", job["result"])
                                    matching = [c for c in knowledge.claims("Atlas", auth) if c["version"] == version]
                                    if matching:
                                        return matching
                            time.sleep(1)
                        self.fail(f"Watcher did not complete source version {version}")
                    first = wait_for(1)
                    self.assertTrue(any(c["person"].casefold() == "mira" and c["role"] == "performed" and c["environment"].casefold() == "staging" for c in first), first)
                    file.write_text("Mira performed the production cache recovery.", encoding="utf-8")
                    second = wait_for(2)
                    self.assertTrue(any(c["person"].casefold() == "mira" and c["role"] == "performed" and c["environment"].casefold() == "production" for c in second), second)
                    self.assertTrue(any("production" in hit["text"] for hit in retrieval.search("Atlas", "Who performed production cache recovery?")))
                    self.assertTrue(any(c["version"] == 2 for c in graph.graph_view("Atlas", auth)["claims"]))
                finally:
                    sources.sessions.pop("real-watcher-test", None)
                    proc.send_signal(signal.SIGINT)
                    stdout, stderr = proc.communicate(timeout=10)
                    server.should_exit = True
                    thread.join(10)
                self.assertEqual(proc.returncode, 0, (stdout, stderr))


if __name__ == "__main__":
    unittest.main()
