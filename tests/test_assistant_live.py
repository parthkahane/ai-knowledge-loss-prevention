"""Opt-in real Ollama and Qdrant question-answering check."""
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from backend import assistant, retrieval, sources


@unittest.skipUnless(os.getenv("EDI_REAL_ASSISTANT_TEST") == "1", "requires Qdrant and Ollama")
class RealAssistantTest(unittest.TestCase):
    def test_atlas_question_and_unsupported_command(self):
        collection = "test_" + uuid.uuid4().hex
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"EDI_SQLITE_PATH": str(Path(directory) / "test.sqlite3"), "EDI_DEMO_PASSWORD": "test"}), patch.object(retrieval, "COLLECTION", collection):
            try:
                for path in Path("data/demo/initial").iterdir():
                    sources.ingest("Atlas", path.name, path.name, path.read_bytes())
                retrieval.index_project("Atlas")
                token = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]
                answer = assistant.ask("Atlas", assistant.Question(question="What should we check first before an Atlas production rollback?"), token)
                print("Answer:", answer["status"], answer["answer"])
                print("Citations:", answer["citations"])
                self.assertEqual(answer["status"], "answered")
                self.assertTrue(any(c["filename"] == "release_email.txt" and "backup timestamp" in c["quote"].lower() for c in answer["citations"]))
                missing = assistant.ask("Atlas", assistant.Question(question="What exact shell command restores Atlas?"), token)
                print("Unsupported command:", missing["status"])
                self.assertEqual(missing["status"], "insufficient_evidence")
            finally:
                retrieval.qdrant(f"/collections/{collection}", "DELETE")
