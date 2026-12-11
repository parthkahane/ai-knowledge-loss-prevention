import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from backend import assistant, sources
from tests.index_helpers import index_for_test


class AssistantTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.temp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test"})
        self.env.start()
        sources.sessions.clear()
        self.auth = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]
        src = sources.ingest("Atlas", "email", "email.txt", b"First confirm the target backup timestamp before rollback.")
        self.hit = {"chunk_id": f'{src["source_id"]}:1:0', "source_id": src["source_id"], "version": 1, "filename": "email.txt", "text": "First confirm the target backup timestamp before rollback.", "score": 0.8}

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_valid_and_forged_citations(self):
        good = {"sufficient": True, "answer": "Confirm the target backup timestamp.", "citations": [{"chunk_id": self.hit["chunk_id"], "quote": "confirm the target backup timestamp"}]}
        with patch.object(assistant.retrieval, "search", return_value=[self.hit]), patch.object(assistant, "generate", return_value=good):
            answer = assistant.ask("Atlas", assistant.Question(question="What is the first check?"), self.auth)
            self.assertEqual(answer["status"], "answered")
            self.assertEqual(answer["citations"][0]["filename"], "email.txt")
            with self.assertRaises(HTTPException) as exc:
                assistant.ask("Borealis", assistant.Question(question="What is the first check?"), self.auth)
            self.assertEqual(exc.exception.status_code, 403)
        for bad_citation in [{"chunk_id": "fake", "quote": "confirm the target backup timestamp"}, {"chunk_id": self.hit["chunk_id"], "quote": "invented quote"}]:
            with self.assertRaises(ValueError):
                assistant.validate_response({**good, "citations": [bad_citation]}, [self.hit])

    def test_offline_fallback_and_missing_command(self):
        with patch.object(assistant.retrieval, "search", side_effect=RuntimeError("offline")), patch.object(assistant, "generate", side_effect=RuntimeError("offline")):
            result = assistant.ask("Atlas", assistant.Question(question="What backup timestamp should I confirm?"), self.auth)
            self.assertEqual((result["status"], result["retrieval_mode"]), ("model_unavailable", "keyword_fallback"))
            self.assertEqual(result["passages"][0]["filename"], "email.txt")
            result = assistant.ask("Atlas", assistant.Question(question="What shell command restores the backup?"), self.auth)
            self.assertEqual(result["status"], "insufficient_evidence")
            self.assertEqual(result["citations"], [])

    def test_sources_changed_during_generation(self):
        def change_source(question, hits):
            sources.ingest("Atlas", "email", "email.txt", b"A replacement document.")
            index_for_test()
            return {"sufficient": True, "answer": "Confirm it.", "citations": [{"chunk_id": self.hit["chunk_id"], "quote": "confirm the target backup timestamp"}]}
        with patch.object(assistant.retrieval, "search", return_value=[self.hit]), patch.object(assistant, "generate", side_effect=change_source):
            answer = assistant.ask("Atlas", assistant.Question(question="What backup timestamp?"), self.auth)
            self.assertEqual(answer["status"], "sources_changed")
            self.assertEqual(answer["passages"], [])

    def test_shell_command_must_match_question_terms(self):
        unrelated = {**self.hit, "text": "Atlas deployment instructions:\n```bash\necho deploy\n```"}
        result = assistant.command_evidence([unrelated], "What exact shell command restores Atlas?")
        self.assertEqual(result["status"], "insufficient_evidence")
        relevant = {**self.hit, "text": "Atlas restore instructions:\n```bash\necho restore\n```"}
        result = assistant.command_evidence([relevant], "What exact shell command restores Atlas?")
        self.assertEqual(result["status"], "extractive_command")
        self.assertEqual(result["citations"][0]["quote"], "```bash\necho restore\n```")
        self.assertEqual(assistant.command_evidence([relevant], "What command?")["status"], "insufficient_evidence")


if __name__ == "__main__":
    unittest.main()
