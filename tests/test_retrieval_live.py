"""Opt-in integration check: real Ollama embeddings and temporary Qdrant."""
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from backend import retrieval, sources


@unittest.skipUnless(os.getenv("EDI_REAL_RETRIEVAL_TEST") == "1", "requires isolated Qdrant and Ollama")
class RealRetrievalTest(unittest.TestCase):
    def test_index_search_replace_delete(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"EDI_SQLITE_PATH": str(Path(directory) / "test.sqlite3"), "EDI_AUTO_GRAPH_SYNC": "0"}):
            with patch.object(retrieval, "COLLECTION", "test_" + uuid.uuid4().hex):
                collection = retrieval.COLLECTION
                names = [item["name"] for item in retrieval.qdrant("/collections")["result"]["collections"]]
                if collection in names:
                    raise RuntimeError("Temporary test collection already exists")
                dimension = len(retrieval.embed(["temporary test passage"])[0])
                retrieval.qdrant(f"/collections/{collection}", "PUT", {"vectors": {"size": dimension, "distance": "Cosine"}})
                self.addCleanup(retrieval.qdrant, f"/collections/{collection}", "DELETE")
                folder = Path("data/demo/initial")
                documents = [sources.ingest("Atlas", p.name, p.name, p.read_bytes()) for p in sorted(folder.iterdir())]
                self.assertEqual(retrieval.index_project("Atlas")["indexed"], 3)
                hits = retrieval.search("Atlas", "What is the first check before an Atlas production rollback?", 3)
                print("Retrieval order:", [(hit["filename"], round(hit["score"], 3)) for hit in hits])
                self.assertEqual(hits[0]["filename"], "release_email.txt")
                source = sources.ingest("Atlas", "release_email.txt", "release_email.txt", b"The recovery key is kept in the safe.")
                self.assertEqual(source["status"], "updated")
                with patch.object(retrieval, "qdrant", side_effect=RuntimeError("simulated Qdrant outage")):
                    with self.assertRaises(RuntimeError):
                        retrieval.index_project("Atlas")
                old = retrieval.search("Atlas", "What is the first check before an Atlas production rollback?", 10)
                self.assertTrue(any(hit["filename"] == "release_email.txt" and hit["version"] == 1 for hit in old))
                self.assertEqual(retrieval.index_project("Atlas")["activated"], 1)
                updated = retrieval.search("Atlas", "Where is the recovery key kept?", 10)
                self.assertTrue(any("recovery key" in hit["text"] for hit in updated))
                self.assertFalse(any(hit["filename"] == "release_email.txt" and hit["version"] == 1 for hit in updated))
                sources.sessions["test"] = "atlas"
                sources.delete_source("Atlas", source["source_id"], "Bearer test")
                deleted = retrieval.search("Atlas", "Where is the recovery key kept?", 10)
                self.assertFalse(any(hit["filename"] == "release_email.txt" for hit in deleted))
                self.assertEqual(len(documents), 3)
