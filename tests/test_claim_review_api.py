"""Exercise authorization and claim review over actual local HTTP without httpx."""
import json
import os
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

import uvicorn
from backend.main import app
from backend import sources


class ClaimReviewHttpTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.temp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test", "EDI_AUTO_PROCESS_UPLOADS": "0", "EDI_AUTO_GRAPH_SYNC": "0"})
        self.env.start()
        self.addCleanup(self.env.stop)
        sources.sessions.clear()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.base = f"http://127.0.0.1:{port}"
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        deadline = time.monotonic() + 10
        while not self.server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(self.server.started, "Test HTTP server did not start")
        self.reviewer = self.login("reviewer")
        self.member = self.login("atlas")

    def stop_server(self):
        self.server.should_exit = True
        self.thread.join(10)

    def request(self, path, method="GET", token=None, data=None, content_type="application/json"):
        headers = {"Content-Type": content_type}
        if token:
            headers["Authorization"] = "Bearer " + token
        if data is not None and not isinstance(data, bytes):
            data = json.dumps(data).encode()
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def login(self, username):
        status, response = self.request("/api/login", "POST", data={"username": username, "password": "test"})
        self.assertEqual(status, 200)
        return response["token"]

    def test_http_manual_review_and_access(self):
        boundary = "review-test-boundary"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"note.txt\"\r\n"
                "Content-Type: text/plain\r\n\r\nAsha performed a production restore.\r\n"
                f"--{boundary}--\r\n").encode()
        status, upload = self.request("/api/projects/Atlas/sources", "POST", self.reviewer, body, f"multipart/form-data; boundary={boundary}")
        self.assertEqual(status, 200)
        status, chunks = self.request(f"/api/projects/Atlas/sources/{upload['source_id']}/chunks", token=self.member)
        self.assertEqual(status, 200)
        claim = {"chunk_id": chunks[0]["id"], "person": "Asha", "process": "restore", "environment": "production", "role": "performed", "quote": "Asha performed a production restore."}
        self.assertEqual(self.request("/api/projects/Atlas/claims/manual", "POST", self.member, claim)[0], 403)
        status, added = self.request("/api/projects/Atlas/claims/manual", "POST", self.reviewer, claim)
        self.assertEqual(status, 200)
        claim_id = added["id"]
        review = {**claim, "expected_revision": 1, "decision": "rejected", "comment": "Incorrect attribution"}
        self.assertEqual(self.request(f"/api/projects/Atlas/claims/{claim_id}/review", "PUT", self.reviewer, review)[0], 200)
        self.assertEqual(self.request("/api/projects/Atlas/claims", token=self.member)[1], [])
        self.assertEqual(self.request("/api/projects/Atlas/claims?include_rejected=true", token=self.member)[1][0]["review_state"], "rejected")
        self.assertEqual(self.request(f"/api/projects/Borealis/claims/{claim_id}/history", token=self.member)[0], 403)
        self.assertEqual(self.request(f"/api/projects/Atlas/claims/{claim_id}/history", token=self.member)[1][0]["comment"], "Incorrect attribution")
