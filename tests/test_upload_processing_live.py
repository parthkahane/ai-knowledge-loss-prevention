"""Opt-in live multipart upload check with disposable Qdrant/Neo4j and Ollama."""
import json
import os
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import uvicorn
from backend import graph, main, retrieval, sources


@unittest.skipUnless(os.getenv("EDI_REAL_UPLOAD_TEST") == "1", "requires isolated Qdrant, Neo4j and Ollama")
class RealUploadProcessingTest(unittest.TestCase):
    def test_two_uploads_are_automatically_processed(self):
        with tempfile.TemporaryDirectory() as temporary:
            env = {"EDI_SQLITE_PATH": str(Path(temporary) / "test.sqlite3"), "EDI_DEMO_PASSWORD": "test", "EDI_AUTO_PROCESS_UPLOADS": "1"}
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="error"))
            base = f"http://127.0.0.1:{port}"
            with patch.dict(os.environ, env):
                thread = threading.Thread(target=server.run, daemon=True)
                thread.start()
                deadline = time.monotonic() + 10
                while not server.started and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(server.started)
                try:
                    login = urllib.request.Request(base + "/api/login", data=json.dumps({"username": "atlas", "password": "test"}).encode(), headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(login, timeout=10) as response:
                        token = json.load(response)["token"]
                    def upload(filename, text):
                        boundary = "exam-upload-boundary"
                        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\nContent-Type: text/plain\r\n\r\n{text}\r\n--{boundary}--\r\n").encode()
                        req = urllib.request.Request(base + "/api/projects/Atlas/sources", data=body,
                            headers={"Authorization": "Bearer " + token, "Content-Type": "multipart/form-data; boundary=" + boundary})
                        with urllib.request.urlopen(req, timeout=10) as response:
                            return json.load(response)
                    self.assertEqual(upload("first.txt", "Lina performed the staging cache recovery.")["processing"], "queued")
                    self.assertEqual(upload("second.txt", "Omar observed the staging cache recovery.")["processing"], "queued")
                    deadline = time.monotonic() + 240
                    while time.monotonic() < deadline:
                        with sources.database() as conn:
                            queue = conn.execute("SELECT * FROM processing_queue WHERE project='Atlas'").fetchone()
                            rows = conn.execute("SELECT status FROM processing_jobs WHERE project='Atlas' ORDER BY created_at").fetchall()
                        if queue and queue["requested_generation"] == 2 and queue["completed_generation"] == 2 and rows and all(r["status"] != "running" for r in rows):
                            self.assertEqual(rows[-1]["status"], "completed")
                            break
                        time.sleep(1)
                    else:
                        self.fail("Upload processing did not finish")
                    auth = "Bearer " + token
                    claims = graph.graph_view("Atlas", auth)["claims"]
                    self.assertTrue(any(c["person"].casefold() == "lina" and c["role"] == "performed" for c in claims), claims)
                    self.assertTrue(any(c["person"].casefold() == "omar" and c["role"] == "observed" for c in claims), claims)
                    hits = retrieval.search("Atlas", "Who performed the staging cache recovery?")
                    self.assertTrue(any(hit["filename"] == "first.txt" for hit in hits), hits)
                finally:
                    server.should_exit = True
                    thread.join(10)


if __name__ == "__main__":
    unittest.main()
