import io
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from backend import launcher


class LauncherTest(unittest.TestCase):
    def result(self, output="", code=0):
        return subprocess.CompletedProcess([], code, stdout=output, stderr="")

    @patch.object(launcher, "port_open", return_value=False)
    @patch.object(launcher.subprocess, "run")
    def test_existing_container_is_started_without_recreation(self, run, port):
        run.side_effect = [self.result("existing-container\n"), self.result()]
        status, _ = launcher.compose_start("neo4j", 7474, {})
        self.assertEqual(status, "ok")
        self.assertEqual(run.call_args_list[1].args[0], ["docker", "compose", "start", "neo4j"])

    @patch.object(launcher, "port_open", return_value=True)
    @patch.object(launcher.subprocess, "run")
    def test_unknown_port_is_never_replaced(self, run, port):
        run.return_value = self.result("")
        status, message = launcher.compose_start("qdrant", 6333, {})
        self.assertEqual(status, "conflict")
        self.assertIn("left untouched", message)
        self.assertEqual(run.call_count, 1)

    @patch.object(launcher, "port_open", return_value=True)
    @patch.object(launcher.subprocess, "run")
    def test_stopped_existing_container_does_not_claim_someone_elses_port(self, run, port):
        run.side_effect = [self.result("existing-container\n"), self.result("{}")]
        status, _ = launcher.compose_start("neo4j", 7474, {})
        self.assertEqual(status, "conflict")
        self.assertEqual(run.call_count, 2)

    @patch.object(launcher, "port_open", return_value=True)
    @patch.object(launcher.subprocess, "run")
    def test_running_container_owns_its_listening_port(self, run, port):
        bindings = '{"7474/tcp":[{"HostIp":"127.0.0.1","HostPort":"7474"}]}'
        run.side_effect = [self.result("existing-container\n"), self.result(bindings), self.result()]
        self.assertEqual(launcher.compose_start("neo4j", 7474, {})[0], "ok")
        self.assertEqual(run.call_args_list[2].args[0], ["docker", "compose", "start", "neo4j"])

    @patch.object(launcher, "port_open", return_value=False)
    @patch.object(launcher.subprocess, "run")
    def test_missing_container_is_created_without_dependencies(self, run, port):
        run.side_effect = [self.result(""), self.result()]
        self.assertEqual(launcher.compose_start("qdrant", 6333, {})[0], "ok")
        self.assertEqual(run.call_args_list[1].args[0], ["docker", "compose", "up", "-d", "--no-deps", "qdrant"])

    @patch.object(launcher, "port_open", return_value=False)
    @patch.object(launcher.subprocess, "run", side_effect=FileNotFoundError())
    def test_docker_failure_is_reported(self, run, port):
        status, message = launcher.compose_start("qdrant", 6333, {})
        self.assertEqual(status, "unavailable")
        self.assertIn("Docker", message)

    @patch.object(launcher, "port_open", return_value=True)
    @patch.object(launcher.subprocess, "run", side_effect=FileNotFoundError())
    def test_unverifiable_occupied_port_is_not_used(self, run, port):
        self.assertEqual(launcher.compose_start("qdrant", 6333, {})[0], "conflict")

    def test_model_names_accept_latest_tag(self):
        response = b'{"models":[{"name":"qwen3:8b"},{"name":"nomic-embed-text:latest"}]}'
        with patch.object(launcher, "request", return_value=response):
            self.assertEqual(launcher.model_status({}), [])

    def test_backend_graph_connection_uses_authenticated_project_route(self):
        login = b'{"token":"test-token","projects":{"Atlas":"reviewer"}}'
        with patch.object(launcher, "request", side_effect=[login, b'{"claims":[]}']) as request:
            self.assertTrue(launcher.backend_graph_works("test"))
            self.assertTrue(request.call_args.args[0].endswith('/api/projects/Atlas/graph'))
        with patch.object(launcher, "request", side_effect=OSError("offline")):
            self.assertFalse(launcher.backend_graph_works("test"))

    def test_frontend_proxy_checks_unauthenticated_route(self):
        body = ('{"status":"ok","service":"knowledge-lens-api","workspace":"' + launcher.workspace_id() + '"}').encode()
        with patch.object(launcher, "request", return_value=body):
            self.assertTrue(launcher.frontend_proxy_works())
        with patch.object(launcher, "request", return_value=b'{"status":"ok","service":"knowledge-lens-api","workspace":"another"}'):
            self.assertFalse(launcher.frontend_proxy_works())
        with patch.object(launcher, "request", return_value=b'{}'):
            self.assertFalse(launcher.frontend_proxy_works())

    def test_check_mode_never_starts_services(self):
        with patch.object(launcher, "report", return_value=({"Backend": True}, [])), patch.object(launcher, "compose_start") as start, redirect_stdout(io.StringIO()):
            self.assertEqual(launcher.main(["--check"]), 0)
            start.assert_not_called()

    def test_shutdown_targets_only_owned_running_processes(self):
        running, stopped = Mock(), Mock()
        running.pid, stopped.pid = 12345, 67890
        running.poll.return_value, stopped.poll.return_value = None, 0
        with patch.object(launcher.os, "killpg") as kill:
            launcher.shutdown_owned([running, stopped])
        kill.assert_called_once_with(12345, launcher.signal.SIGTERM)


if __name__ == "__main__":
    unittest.main()
