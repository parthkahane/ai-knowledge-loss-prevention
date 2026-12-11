import os
import hashlib
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from backend import retrieval, sources
from tests.index_helpers import index_for_test


class RetrievalTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.temp.name + "/test.db", "EDI_DEMO_PASSWORD": "test", "EDI_AUTO_GRAPH_SYNC": "0"})
        self.env.start()
        sources.sessions.clear()
        self.auth = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_results_must_belong_to_active_authorized_source(self):
        original = sources.ingest("Atlas", "a", "a.txt", b"old passage")
        sources.ingest("Atlas", "a", "a.txt", b"new passage")
        index_for_test()
        foreign = sources.ingest("Borealis", "b", "b.txt", b"private passage")
        results = {"result": {"points": [
            {"score": 0.99, "payload": {"project": "Atlas", "chunk_id": f'{original["source_id"]}:1:0'}},
            {"score": 0.98, "payload": {"project": "Atlas", "chunk_id": f'{foreign["source_id"]}:1:0'}},
            {"score": 0.97, "payload": {"project": "Atlas", "chunk_id": f'{original["source_id"]}:2:0', "text_hash": hashlib.sha256(b"new passage").hexdigest()}},
        ]}}
        with patch.object(retrieval, "embed", return_value=[[0.1, 0.2]]), patch.object(retrieval, "ensure_collection"), patch.object(retrieval, "qdrant", return_value=results):
            hits = retrieval.search_endpoint("Atlas", retrieval.SearchQuery(query="passage"), self.auth)["results"]
            self.assertEqual([x["text"] for x in hits], ["new passage"])
            with self.assertRaises(HTTPException) as exc:
                retrieval.search_endpoint("Borealis", retrieval.SearchQuery(query="passage"), self.auth)
            self.assertEqual(exc.exception.status_code, 403)
            sources.delete_source("Atlas", original["source_id"], self.auth)
            self.assertEqual(retrieval.search("Atlas", "passage"), [])

    def test_nomic_prefixes_for_search_and_documents(self):
        with patch.dict(os.environ, {"EDI_EMBED_MODEL": "nomic-embed-text"}), patch.object(retrieval, "request_json", return_value={"embeddings": [[1.0]]}) as request:
            retrieval.embed(["example"], "query")
            self.assertEqual(request.call_args.args[2]["input"], ["search_query: example"])
            retrieval.embed(["example"])
            self.assertEqual(request.call_args.args[2]["input"], ["search_document: example"])

    def test_failed_index_preserves_previous_version_and_retry_activates(self):
        src = sources.ingest("Atlas", "a", "a.txt", b"old passage")
        old_id = f'{src["source_id"]}:1:0'
        sources.ingest("Atlas", "a", "a.txt", b"new passage")
        with patch.object(retrieval, "embed", side_effect=RuntimeError("offline")):
            with self.assertRaises(RuntimeError):
                retrieval.index_project("Atlas")
        self.assertEqual(sources.get_chunk("Atlas", old_id, self.auth)["text"], "old passage")
        self.assertEqual(sources.list_sources("Atlas", self.auth)[0]["pending_version"], 2)
        self.assertEqual(index_for_test()["activated"], 1)
        self.assertEqual(retrieval.active_chunks("Atlas")[0]["text"], "new passage")
        with self.assertRaises(HTTPException):
            sources.get_chunk("Atlas", old_id, self.auth)

    def test_concurrent_newer_edit_is_not_promoted_by_stale_index(self):
        src = sources.ingest("Atlas", "a", "a.txt", b"first")
        sources.ingest("Atlas", "a", "a.txt", b"second")
        def update_during_index(texts):
            sources.ingest("Atlas", "a", "a.txt", b"third")
            return [[0.1] for _ in texts]
        with patch.object(retrieval, "embed", side_effect=update_during_index), patch.object(retrieval, "ensure_collection"), patch.object(retrieval, "qdrant"):
            result = retrieval.index_project("Atlas")
        self.assertEqual(result["activated"], 0)
        row = sources.list_sources("Atlas", self.auth)[0]
        self.assertEqual((row["active_version"], row["pending_version"]), (1, 3))
        self.assertEqual(sources.get_chunk("Atlas", f'{src["source_id"]}:1:0', self.auth)["text"], "first")
        index_for_test()
        self.assertEqual(retrieval.active_chunks("Atlas")[0]["text"], "third")

    def test_unchanged_pending_file_does_not_create_more_versions(self):
        src = sources.ingest("Atlas", "a", "a.txt", b"first")
        pending = sources.ingest("Atlas", "a", "a.txt", b"second")
        again = sources.ingest("Atlas", "a", "a.txt", b"second")
        self.assertEqual((pending["version"], again["version"], again["status"]), (2, 2, "unchanged"))
        sources.ingest("Atlas", "a", "a.txt", b"first")
        self.assertIsNone(sources.list_sources("Atlas", self.auth)[0]["pending_version"])
        index_for_test()
        self.assertEqual(sources.get_chunk("Atlas", f'{src["source_id"]}:1:0', self.auth)["text"], "first")


if __name__ == "__main__":
    unittest.main()
