import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from backend import documentation, knowledge, sources


class DocumentationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.temp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test"})
        self.env.start()
        sources.sessions.clear()
        self.member = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]
        self.reviewer = "Bearer " + sources.login(sources.Login(username="reviewer", password="test"))["token"]
        knowledge.mark_critical("Atlas", knowledge.Critical(process="restore", environment="production"), self.reviewer)
        src = sources.ingest("Atlas", "a", "note.txt", b"Asha performed the production restore.")
        claim = {"person": "Asha", "process": "restore", "environment": "production", "role": "performed", "quote": "Asha performed the production restore."}
        with patch.object(knowledge, "model_extract", return_value=[claim]):
            knowledge.extract("Atlas", src["source_id"], self.member)

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_delete_runbook_requires_reviewer_and_updates_coverage(self):
        draft = documentation.create_draft("Atlas", documentation.NewDraft(process="restore", environment="production"), self.member)
        doc_id = draft["id"]
        documentation.edit_runbook("Atlas", doc_id, documentation.EditDraft(expected_version=1, content="Reviewed guide."), self.member)
        review = documentation.ReviewAction(expected_version=2)
        documentation.transition("Atlas", doc_id, "submit", review, self.member)
        documentation.transition("Atlas", doc_id, "approve", review, self.reviewer)
        with self.assertRaises(HTTPException) as denied:
            documentation.delete_runbook("Atlas", doc_id, 2, "approved", self.member)
        self.assertEqual(denied.exception.status_code, 403)
        with self.assertRaises(HTTPException) as conflict:
            documentation.delete_runbook("Atlas", doc_id, 2, "draft", self.reviewer)
        self.assertEqual(conflict.exception.status_code, 409)
        self.assertEqual(knowledge.risks("Atlas", self.member)[0]["documentation_status"], "approved")
        documentation.delete_runbook("Atlas", doc_id, 2, "approved", self.reviewer)
        self.assertEqual(documentation.list_runbooks("Atlas", self.member), [])
        self.assertEqual(knowledge.risks("Atlas", self.member)[0]["documentation_status"], "missing_approved_runbook")
        with self.assertRaises(HTTPException) as missing:
            documentation.read_runbook("Atlas", doc_id, self.member)
        self.assertEqual(missing.exception.status_code, 404)
        with sources.database() as conn:
            self.assertEqual(conn.execute("SELECT action FROM runbook_events WHERE runbook_id=? ORDER BY id DESC", (doc_id,)).fetchone()[0], "deleted")

    def test_approval_closes_only_documentation_gap(self):
        risk = knowledge.risks("Atlas", self.member)[0]
        self.assertEqual((risk["coverage"], risk["documentation_status"]), ("single_practitioner", "missing_approved_runbook"))
        draft = documentation.create_draft("Atlas", documentation.NewDraft(process="restore", environment="production"), self.member)
        self.assertIn("note.txt", draft["content"])
        self.assertIn("[NEEDS REVIEW]", draft["content"])
        doc_id = draft["id"]
        documentation.transition("Atlas", doc_id, "submit", documentation.ReviewAction(expected_version=1), self.member)
        with self.assertRaises(HTTPException) as denied:
            documentation.transition("Atlas", doc_id, "approve", documentation.ReviewAction(expected_version=1), self.member)
        self.assertEqual(denied.exception.status_code, 403)
        with self.assertRaises(HTTPException) as incomplete:
            documentation.transition("Atlas", doc_id, "approve", documentation.ReviewAction(expected_version=1), self.reviewer)
        self.assertEqual(incomplete.exception.status_code, 422)
        documentation.transition("Atlas", doc_id, "reject", documentation.ReviewAction(expected_version=1, comment="Complete steps"), self.reviewer)
        updated = documentation.edit_runbook("Atlas", doc_id, documentation.EditDraft(expected_version=1, content="Verified procedure: consult the approved recovery note."), self.member)
        self.assertEqual(updated["current_version"], 2)
        with self.assertRaises(HTTPException) as conflict:
            documentation.edit_runbook("Atlas", doc_id, documentation.EditDraft(expected_version=1, content="stale"), self.member)
        self.assertEqual(conflict.exception.status_code, 409)
        documentation.transition("Atlas", doc_id, "submit", documentation.ReviewAction(expected_version=2), self.member)
        documentation.transition("Atlas", doc_id, "approve", documentation.ReviewAction(expected_version=2), self.reviewer)
        risk = knowledge.risks("Atlas", self.member)[0]
        self.assertEqual((risk["coverage"], risk["practitioner_count"], risk["documentation_status"]), ("single_practitioner", 1, "approved"))
        result = documentation.read_runbook("Atlas", doc_id, self.member)
        self.assertEqual(len(result["versions"]), 2)
        self.assertEqual(result["history"][0]["actor"], "reviewer")
        with self.assertRaises(HTTPException) as access:
            documentation.read_runbook("Borealis", doc_id, self.member)
        self.assertEqual(access.exception.status_code, 403)

    def test_changed_source_blocks_approval_of_existing_draft(self):
        draft = documentation.create_draft("Atlas", documentation.NewDraft(process="restore", environment="production"), self.reviewer)
        documentation.edit_runbook("Atlas", draft["id"], documentation.EditDraft(expected_version=1, content="Reviewed fictional procedure."), self.reviewer)
        documentation.transition("Atlas", draft["id"], "submit", documentation.ReviewAction(expected_version=2), self.reviewer)
        sources.ingest("Atlas", "a", "note.txt", b"Asha performed a different production restore.")
        with self.assertRaises(HTTPException) as stale:
            documentation.transition("Atlas", draft["id"], "approve", documentation.ReviewAction(expected_version=2), self.reviewer)
        self.assertEqual(stale.exception.status_code, 409)
        self.assertIn("source", stale.exception.detail)

    def test_source_change_reopens_documentation_gap(self):
        draft = documentation.create_draft("Atlas", documentation.NewDraft(process="restore", environment="production"), self.reviewer)
        documentation.edit_runbook("Atlas", draft["id"], documentation.EditDraft(expected_version=1, content="Reviewed fictional procedure."), self.reviewer)
        action = documentation.ReviewAction(expected_version=2)
        documentation.transition("Atlas", draft["id"], "submit", action, self.reviewer)
        documentation.transition("Atlas", draft["id"], "approve", action, self.reviewer)
        self.assertEqual(knowledge.risks("Atlas", self.reviewer)[0]["documentation_status"], "approved")
        sources.ingest("Atlas", "a", "note.txt", b"Asha performed a different production restore.")
        self.assertEqual(knowledge.risks("Atlas", self.reviewer)[0]["documentation_status"], "missing_approved_runbook")

    def test_attached_source_is_audited_and_reopens_gap_when_changed(self):
        extra = sources.ingest("Atlas", "extra", "reviewer_note.md", b"Confirm the backup timestamp with the owner.")
        draft = documentation.create_draft("Atlas", documentation.NewDraft(process="restore", environment="production"), self.member)
        attach = documentation.AttachSource(source_id=extra["source_id"], expected_version=1)
        self.assertEqual(documentation.attach_source("Atlas", draft["id"], attach, self.member)["status"], "attached")
        self.assertEqual(documentation.attach_source("Atlas", draft["id"], attach, self.member)["status"], "already_attached")
        details = documentation.read_runbook("Atlas", draft["id"], self.member)
        self.assertEqual({s["filename"] for s in details["sources"]}, {"note.txt", "reviewer_note.md"})
        self.assertEqual(sum(h["action"] == "source_attached" for h in details["history"]), 1)
        documentation.edit_runbook("Atlas", draft["id"], documentation.EditDraft(expected_version=1, content="Confirm the backup timestamp; see reviewer note."), self.member)
        action = documentation.ReviewAction(expected_version=2)
        documentation.transition("Atlas", draft["id"], "submit", action, self.member)
        documentation.transition("Atlas", draft["id"], "approve", action, self.reviewer)
        self.assertEqual(knowledge.risks("Atlas", self.member)[0]["documentation_status"], "approved")
        sources.ingest("Atlas", "extra", "reviewer_note.md", b"Confirm the updated timestamp with the owner.")
        self.assertEqual(knowledge.risks("Atlas", self.member)[0]["documentation_status"], "missing_approved_runbook")
        details = documentation.read_runbook("Atlas", draft["id"], self.member)
        self.assertEqual(next(s for s in details["sources"] if s["filename"] == "reviewer_note.md")["status"], "pending_replacement")

    def test_attach_enforces_project_state_and_current_source(self):
        draft = documentation.create_draft("Atlas", documentation.NewDraft(process="restore", environment="production"), self.member)
        foreign = sources.ingest("Borealis", "foreign", "foreign.txt", b"A private Borealis note.")
        with self.assertRaises(HTTPException) as denied:
            documentation.attach_source("Atlas", draft["id"], documentation.AttachSource(source_id=foreign["source_id"], expected_version=1), self.member)
        self.assertEqual(denied.exception.status_code, 404)
        source = sources.ingest("Atlas", "extra", "extra.txt", b"A source with useful information.")
        with self.assertRaises(HTTPException) as stale:
            documentation.attach_source("Atlas", draft["id"], documentation.AttachSource(source_id=source["source_id"], expected_version=2), self.member)
        self.assertEqual(stale.exception.status_code, 409)
        sources.ingest("Atlas", "extra", "extra.txt", b"An updated source with useful information.")
        with self.assertRaises(HTTPException) as pending:
            documentation.attach_source("Atlas", draft["id"], documentation.AttachSource(source_id=source["source_id"], expected_version=1), self.member)
        self.assertEqual(pending.exception.status_code, 409)
        documentation.transition("Atlas", draft["id"], "submit", documentation.ReviewAction(expected_version=1), self.member)
        with self.assertRaises(HTTPException) as submitted:
            documentation.attach_source("Atlas", draft["id"], documentation.AttachSource(source_id=source["source_id"], expected_version=1), self.member)
        self.assertEqual(submitted.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
