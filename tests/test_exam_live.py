"""Opt-in live workflow using disposable Qdrant/Neo4j and temporary SQLite."""
import os
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from backend import assistant, demo, documentation, graph, knowledge, processing, retrieval, sources


@unittest.skipUnless(os.getenv("EDI_REAL_EXAM_TEST") == "1", "requires isolated Qdrant, Neo4j and Ollama")
class RealExamTest(unittest.TestCase):
    def setUp(self):
        suffix = uuid.uuid4().hex
        self.collection = "edi_exam_test_" + suffix
        self.namespace = "edi_exam_test_" + suffix
        self.env = patch.dict(os.environ, {"EDI_GRAPH_NAMESPACE": self.namespace, "EDI_AUTO_GRAPH_SYNC": "0", "EDI_AUTO_PROCESS": "0"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.collection_patch = patch.object(retrieval, "COLLECTION", self.collection)
        self.collection_patch.start()
        self.addCleanup(self.collection_patch.stop)
        names = [entry["name"] for entry in retrieval.qdrant("/collections")["result"]["collections"]]
        if self.collection in names:
            raise RuntimeError("Temporary test collection already exists")
        size = len(retrieval.embed(["temporary test passage"])[0])
        retrieval.qdrant(f"/collections/{self.collection}", "PUT", {"vectors": {"size": size, "distance": "Cosine"}})
        self.addCleanup(retrieval.qdrant, f"/collections/{self.collection}", "DELETE")
        self.addCleanup(graph.execute, [{"statement": "MATCH (n {namespace:$ns}) DETACH DELETE n", "parameters": {"ns": self.namespace}}])

    def test_atlas_workflow(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "demos"
            demo_id = demo.create_demo(base)
            with patch.dict(os.environ, {"EDI_SQLITE_PATH": demo.settings(demo_id, base)["EDI_SQLITE_PATH"], "EDI_DEMO_PASSWORD": "test"}):
                reviewer = "Bearer " + sources.login(sources.Login(username="reviewer", password="test"))["token"]
                borealis = "Bearer " + sources.login(sources.Login(username="borealis", password="test"))["token"]
                with self.assertRaises(HTTPException) as denied:
                    knowledge.risks("Atlas", borealis)
                self.assertEqual(denied.exception.status_code, 403)

                def run_processing():
                    job = processing.start_job("Atlas", reviewer)["job"]
                    deadline = time.monotonic() + 240
                    while job["status"] == "running" and time.monotonic() < deadline:
                        time.sleep(1)
                        job = processing.latest_job("Atlas", reviewer)["job"]
                    self.assertEqual(job["status"], "completed", job["result"])
                    return job["result"]

                first = run_processing()
                self.assertEqual((first["index"]["indexed"], first["graph"]["claims"]), (3, 5))
                self.assertEqual(len(graph.graph_view("Atlas", reviewer)["claims"]), 5)
                risk = knowledge.risks("Atlas", reviewer)[0]
                self.assertEqual((risk["coverage"], risk["documentation_status"]), ("single_practitioner", "missing_approved_runbook"))
                answer = assistant.ask("Atlas", assistant.Question(question="What should we check first before an Atlas production rollback?"), reviewer)
                self.assertEqual(answer["status"], "answered", answer)
                self.assertTrue(any(c["filename"] == "release_email.txt" and "backup timestamp" in c["quote"] for c in answer["citations"]))
                missing = assistant.ask("Atlas", assistant.Question(question="What exact shell command restores Atlas?"), reviewer)
                self.assertEqual(missing["status"], "insufficient_evidence")

                later = (demo.ROOT / "data/demo/later/handover_update.txt").read_bytes()
                sources.ingest("Atlas", "upload:handover_update.txt", "handover_update.txt", later)
                run_processing()
                active = knowledge.claims("Atlas", reviewer)
                self.assertTrue(any(c["person"].casefold() == "sana" and c["role"] == "performed" and c["environment"].casefold() == "staging" for c in active), active)
                risk = knowledge.risks("Atlas", reviewer)[0]
                self.assertEqual((risk["coverage"], risk["practitioner_count"]), ("single_practitioner", 1))

                draft = documentation.create_draft("Atlas", documentation.NewDraft(process="database rollback", environment="production"), reviewer)
                self.assertIn("[NEEDS REVIEW]", draft["content"])
                note = (demo.ROOT / "data/demo/later/reviewer_note.md").read_text(encoding="utf-8")
                note_source = sources.ingest("Atlas", "upload:reviewer_note.md", "reviewer_note.md", note.encode())
                content = "# Fictional reviewed demo runbook\n\n" + note
                edited = documentation.edit_runbook("Atlas", draft["id"], documentation.EditDraft(content=content, expected_version=1), reviewer)
                documentation.attach_source("Atlas", draft["id"], documentation.AttachSource(source_id=note_source["source_id"], expected_version=edited["current_version"]), reviewer)
                action = documentation.ReviewAction(expected_version=edited["current_version"])
                documentation.transition("Atlas", draft["id"], "submit", action, reviewer)
                documentation.transition("Atlas", draft["id"], "approve", action, reviewer)
                risk = knowledge.risks("Atlas", reviewer)[0]
                self.assertEqual((risk["coverage"], risk["practitioner_count"], risk["documentation_status"]), ("single_practitioner", 1, "approved"))

                # A source unrelated to the Atlas fixtures must use the same general pipeline.
                text = "Nikhil performed the production certificate renewal."
                fresh = sources.ingest("Atlas", "upload:certificate.txt", "certificate.txt", text.encode())
                result = knowledge.extract("Atlas", fresh["source_id"], reviewer)
                self.assertEqual(result["status"], "extracted")
                claims = knowledge.claims("Atlas", reviewer)
                self.assertTrue(any(c["person"].casefold() == "nikhil" and c["process"].casefold() == "certificate renewal" and c["role"] == "performed" and c["environment"].casefold() == "production" for c in claims), claims)
                knowledge.mark_critical("Atlas", knowledge.Critical(process="certificate renewal", environment="production"), reviewer)
                renewal = next(r for r in knowledge.risks("Atlas", reviewer) if r["process"].casefold() == "certificate renewal")
                self.assertEqual((renewal["coverage"], renewal["practitioner_count"]), ("single_practitioner", 1))
                retrieval.index_project("Atlas")
                graph.sync_project("Atlas", reviewer)
                self.assertTrue(any(c["person"].casefold() == "nikhil" for c in graph.graph_view("Atlas", reviewer)["claims"]))
                self.assertTrue(any(h["filename"] == "certificate.txt" for h in retrieval.search("Atlas", "Who performed the production certificate renewal?", 5)))


if __name__ == "__main__":
    unittest.main()
