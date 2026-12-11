import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from backend import directory, knowledge, processing, processing_queue, sources


class DirectoryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.temp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test", "EDI_AUTO_GRAPH_SYNC": "0"})
        self.env.start()
        sources.sessions.clear()
        self.admin = "Bearer " + sources.login(sources.Login(username="reviewer", password="test"))["token"]
        self.atlas = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]

    def tearDown(self):
        sources.sessions.clear()
        self.env.stop()
        self.temp.cleanup()

    def employee(self):
        return directory.NewEmployee(username="rohan", full_name="Rohan Patil", job_title="Engineer", department="Operations", password="strong-pass-123")

    def test_project_members_visible_only_to_authorized_project_users(self):
        directory.create_project(directory.NewProject(name="Apollo"), self.admin)
        directory.create_employee(self.employee(), self.admin)
        directory.assign_member("Apollo", "rohan", directory.Membership(role="member"), self.admin)
        auth = "Bearer " + sources.login(sources.Login(username="rohan", password="strong-pass-123"))["token"]
        self.assertEqual(directory.project_members("Apollo", auth), [{"full_name": "Rohan Patil", "role": "member"}])
        with self.assertRaises(HTTPException) as denied:
            directory.project_members("Atlas", auth)
        self.assertEqual(denied.exception.status_code, 403)
        self.assertEqual({m["full_name"] for m in directory.project_members("Atlas", self.atlas)}, {"reviewer", "atlas"})
        directory.remove_member("Apollo", "rohan", self.admin)
        with self.assertRaises(HTTPException) as revoked:
            directory.project_members("Apollo", auth)
        self.assertEqual(revoked.exception.status_code, 403)

    def test_creation_assignment_review_and_revocation(self):
        self.assertEqual(directory.create_project(directory.NewProject(name="Apollo", description="Recovery"), self.admin)["name"], "Apollo")
        with self.assertRaises(HTTPException) as duplicate:
            directory.create_project(directory.NewProject(name="apollo"), self.admin)
        self.assertEqual(duplicate.exception.status_code, 409)
        directory.create_employee(self.employee(), self.admin)
        with sources.database() as conn:
            stored = conn.execute("SELECT password_hash FROM employees WHERE username='rohan'").fetchone()[0]
        self.assertNotIn("strong-pass-123", stored)
        self.assertTrue(directory.verify_password("strong-pass-123", stored))
        token = sources.login(sources.Login(username="rohan", password="strong-pass-123"))["token"]
        employee = "Bearer " + token
        self.assertEqual(directory.me(employee)["projects"], {})
        with self.assertRaises(HTTPException) as unauthorized:
            directory.directory(employee)
        self.assertEqual(unauthorized.exception.status_code, 403)
        directory.assign_member("Apollo", "rohan", directory.Membership(role="member"), self.admin)
        self.assertEqual(sources.authorize("Apollo", employee), "rohan")
        with self.assertRaises(HTTPException) as forbidden:
            sources.authorize("Atlas", employee)
        self.assertEqual(forbidden.exception.status_code, 403)
        with self.assertRaises(HTTPException):
            knowledge.mark_critical("Apollo", knowledge.Critical(process="restore", environment="production"), employee)
        directory.assign_member("Apollo", "rohan", directory.Membership(role="reviewer"), self.admin)
        self.assertEqual(knowledge.mark_critical("Apollo", knowledge.Critical(process="restore", environment="production"), employee)["status"], "critical")
        directory.remove_member("Apollo", "rohan", self.admin)
        with self.assertRaises(HTTPException) as revoked:
            sources.authorize("Apollo", employee)
        self.assertEqual(revoked.exception.status_code, 403)
        self.assertEqual(knowledge.risks("Apollo", self.admin)[0]["coverage"], "unknown")

    def test_account_security_persistence_and_password_reset(self):
        directory.create_employee(self.employee(), self.admin)
        with self.assertRaises(HTTPException):
            directory.create_employee(self.employee(), self.admin)
        with self.assertRaises(HTTPException):
            directory.create_project(directory.NewProject(name="A/../B"), self.admin)
        with self.assertRaises(HTTPException):
            directory.create_employee(self.employee(), self.atlas)
        token = sources.login(sources.Login(username="rohan", password="strong-pass-123"))["token"]
        directory.edit_employee("rohan", directory.EditEmployee(full_name="Rohan Patil", job_title="Lead", new_password="different-pass-456"), self.admin)
        with self.assertRaises(HTTPException) as invalidated:
            directory.me("Bearer " + token)
        self.assertEqual(invalidated.exception.status_code, 401)
        with self.assertRaises(HTTPException):
            sources.login(sources.Login(username="rohan", password="strong-pass-123"))
        sources.sessions.clear()
        new = sources.login(sources.Login(username="rohan", password="different-pass-456"))
        self.assertEqual(new["projects"], {})
        admin = "Bearer " + sources.login(sources.Login(username="reviewer", password="test"))["token"]
        self.assertEqual(directory.directory(admin)["employees"][0]["job_title"], "Lead")
        self.assertNotIn("password_hash", directory.directory(admin)["employees"][0])

    def test_new_employee_can_schedule_processing(self):
        directory.create_project(directory.NewProject(name="Apollo"), self.admin)
        directory.create_employee(self.employee(), self.admin)
        directory.assign_member("Apollo", "rohan", directory.Membership(role="member"), self.admin)
        with sources.database() as conn:
            processing_queue.request(conn, "Apollo", "rohan")
        with patch.object(processing, "_start_job", return_value={"already_running": False}) as start:
            processing.start_queued("Apollo")
            self.assertEqual(start.call_args.args[0], "Apollo")
            token = start.call_args.args[1]
            self.assertEqual(sources.authorize("Apollo", token), "rohan")
