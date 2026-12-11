"""Queue local processing after a watched folder changes."""
import json
import urllib.error
import urllib.parse
import urllib.request

from backend.instance import database_id, workspace_id

class WatcherError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def request(base, path, payload=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    body = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(base + path, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            result = json.load(response)
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object")
        return result
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise WatcherError("Demo sign-in failed or expired; check EDI_DEMO_PASSWORD and retry", 401) from exc
        if exc.code == 403:
            raise WatcherError("Reviewer does not have access to this project") from exc
        raise WatcherError(f"Backend returned HTTP {exc.code}; check the backend") from exc
    except (OSError, ValueError) as exc:
        raise WatcherError("Backend unavailable or returned invalid data; retrying") from exc


class AutoProcessor:
    def __init__(self, project, password, port=3000):
        self.project = project
        self.base = f"http://127.0.0.1:{port}"
        self.path = "/api/projects/" + urllib.parse.quote(project, safe="")
        self.password = password
        self.token = None
        self.dirty = True  # Recover work that may have been interrupted before queuing.
        self.own_job = None

    def verify(self):
        health = request(self.base, "/api/health")
        if health != {"status": "ok", "service": "knowledge-lens-api", "workspace": workspace_id()}:
            raise WatcherError("Backend is not the expected project checkout; no files were imported")
        if self.token:
            try:
                identity = request(self.base, self.path + "/watcher-identity", token=self.token)
            except WatcherError as exc:
                if exc.status != 401:
                    raise
                self.token = None
        if not self.token:
            login = request(self.base, "/api/login", {"username": "reviewer", "password": self.password})
            self.token = login.get("token")
            if not isinstance(self.token, str) or not self.token:
                raise WatcherError("Backend sign-in returned no session")
            identity = request(self.base, self.path + "/watcher-identity", token=self.token)
        if identity != {"workspace": workspace_id(), "database": database_id()}:
            raise WatcherError("Watcher and backend use different SQLite databases; no files were imported")

    def after_scan(self, result):
        if any(result[k] for k in ("created", "updated", "deleted")):
            self.dirty = True
        info = {}
        if self.own_job:
            latest = request(self.base, self.path + "/processing", token=self.token).get("job")
            if latest and latest.get("id") == self.own_job and latest.get("status") != "running":
                info["previous_job"] = {"id": self.own_job, "status": latest.get("status"),
                                        "errors": latest.get("result", {}).get("errors", [])}
                self.own_job = None
            elif latest and latest.get("id") != self.own_job:
                info["previous_job"] = {"id": self.own_job, "status": "superseded", "errors": []}
                self.own_job = None
        if self.dirty:
            response = request(self.base, self.path + "/processing", {}, self.token)
            job = response.get("job")
            if not isinstance(job, dict) or not job.get("id"):
                raise WatcherError("Backend returned no processing job; retrying")
            if response.get("already_running"):
                info["processing"] = "waiting_for_running_job"
            else:
                self.own_job = job["id"]
                self.dirty = False
                info["processing"] = "started"
            info["job_id"] = job["id"]
        return info
