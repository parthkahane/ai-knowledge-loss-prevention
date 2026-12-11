"""Start the local demo without replacing user services or deleting data."""
import argparse
import base64
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from backend.instance import workspace_id

ROOT = Path(__file__).resolve().parent.parent
APP_TITLE = "AI Knowledge Loss Prevention System"


def request(url, *, data=None, headers=None, timeout=2):
    payload = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, data=payload, headers=headers or {}, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read(1024 * 1024)


def reachable(url):
    try:
        request(url)
        return True
    except (OSError, ValueError):
        return False


def port_open(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def backend_is_ours():
    try:
        schema = json.loads(request("http://127.0.0.1:3000/openapi.json"))
        marker = json.loads(request("http://127.0.0.1:3000/api/health"))
        return schema.get("info", {}).get("title") == APP_TITLE and marker == {"status": "ok", "service": "knowledge-lens-api", "workspace": workspace_id()} and reachable("http://127.0.0.1:3000/health")
    except (OSError, ValueError, KeyError):
        return False


def frontend_is_ours():
    try:
        return b"Knowledge Lens" in request("http://127.0.0.1:5173/")
    except (OSError, ValueError):
        return False


def login_works(password):
    try:
        body = {"username": "reviewer", "password": password}
        response = json.loads(request("http://127.0.0.1:3000/api/login", data=body, headers={"Content-Type": "application/json"}))
        return bool(response.get("token"))
    except (OSError, ValueError):
        return False


def frontend_proxy_works():
    # Do not send a password through a frontend whose proxy target we do not control.
    try:
        payload = json.loads(request("http://127.0.0.1:5173/api/health"))
        return payload == {"status": "ok", "service": "knowledge-lens-api", "workspace": workspace_id()}
    except (OSError, ValueError):
        return False


def backend_graph_works(password):
    """Check the running backend's actual graph configuration, not just Neo4j's socket."""
    try:
        body = {"username": "reviewer", "password": password}
        login = json.loads(request("http://127.0.0.1:3000/api/login", data=body, headers={"Content-Type": "application/json"}))
        project = next(iter(login["projects"]))
        path = urllib.parse.quote(project, safe="")
        result = json.loads(request(f"http://127.0.0.1:3000/api/projects/{path}/graph", headers={"Authorization": "Bearer " + login["token"]}, timeout=10))
        return isinstance(result.get("claims"), list)
    except (OSError, ValueError, KeyError, StopIteration, TypeError):
        return False


def graph_auth_works(env):
    url = env.get("EDI_NEO4J_URL", "http://127.0.0.1:7474").rstrip("/")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return False
    token = base64.b64encode((env.get("EDI_NEO4J_USER", "neo4j") + ":" + env["EDI_NEO4J_PASSWORD"]).encode()).decode()
    try:
        result = json.loads(request(url + "/db/neo4j/tx/commit", data={"statements": [{"statement": "RETURN 1 AS ok"}]}, headers={"Content-Type": "application/json", "Authorization": "Basic " + token}, timeout=5))
        return not result.get("errors") and result["results"][0]["data"][0]["row"][0] == 1
    except (OSError, ValueError, KeyError, IndexError):
        return False


def model_status(env):
    base = env.get("EDI_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    try:
        data = json.loads(request(base + "/api/tags", timeout=5))
        names = {m.get("name", "") for m in data.get("models", [])}
        requested = [env.get("EDI_OLLAMA_MODEL", "qwen3:8b"), env.get("EDI_EMBED_MODEL", "nomic-embed-text")]
        return [name for name in requested if name not in names and name + ":latest" not in names]
    except (OSError, ValueError, KeyError):
        return None


def wait_for(check, seconds, child=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        if child is not None and child.poll() is not None:
            break
        time.sleep(0.5)
    return False


def compose_start(service, port, env):
    """Reuse an existing container; create one only when none exists."""
    base = ["docker", "compose"]
    try:
        found = subprocess.run(base + ["ps", "-aq", service], cwd=ROOT, env=env, capture_output=True, text=True, timeout=20)
        if found.returncode:
            if port_open(port):
                return "conflict", f"Cannot verify who owns port {port} while Docker Compose is unavailable; it was left untouched."
            return "unavailable", "Docker Compose is unavailable. Start Docker Desktop and enable WSL integration."
        container_ids = found.stdout.split()
        if len(container_ids) > 1:
            return "conflict", f"Multiple {service} containers were found; none were changed."
        existing = bool(container_ids)
        if port_open(port):
            if not existing:
                return "conflict", f"Port {port} is already in use by another service; it was left untouched."
            inspection = subprocess.run(["docker", "inspect", "--format", "{{json .NetworkSettings.Ports}}", container_ids[0]], cwd=ROOT, env=env, capture_output=True, text=True, timeout=20)
            try:
                bindings = json.loads(inspection.stdout) if inspection.returncode == 0 else {}
                published = (bindings or {}).get(f"{port}/tcp") or []
                owns_port = any(item.get("HostPort") == str(port) and item.get("HostIp") in {"127.0.0.1", "0.0.0.0"} for item in published)
            except (ValueError, AttributeError, TypeError):
                owns_port = False
            if not owns_port:
                return "conflict", f"Port {port} is not owned by the existing {service} container; all services were left untouched."
        args = base + (["start", service] if existing else ["up", "-d", "--no-deps", service])
        started = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
        if started.returncode:
            return "unavailable", f"Could not start {service}. Check Docker Desktop and 'docker compose ps -a'."
        return "ok", ""
    except (OSError, subprocess.TimeoutExpired):
        if port_open(port):
            return "conflict", f"Cannot verify who owns port {port} while Docker Compose is unavailable; it was left untouched."
        return "unavailable", "Docker Compose is unavailable or timed out. Start Docker Desktop and enable WSL integration."


def shutdown_owned(children):
    for child in reversed(children):
        if child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    for child in children:
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            print("An owned process did not stop promptly; check the terminal.", flush=True)


def report(env):
    qdrant = env.get("EDI_QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
    neo4j = env.get("EDI_NEO4J_URL", "http://127.0.0.1:7474").rstrip("/")
    ollama = env.get("EDI_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    backend_ok = backend_is_ours() and login_works(env["EDI_DEMO_PASSWORD"])
    graph_ok = reachable(neo4j + "/") and graph_auth_works(env)
    checks = {"Backend and demo sign-in": backend_ok, "Frontend and API proxy": frontend_is_ours() and frontend_proxy_works(),
              "Qdrant": reachable(qdrant + "/readyz"), "Neo4j and authentication": graph_ok,
              "Backend graph connection": backend_ok and graph_ok and backend_graph_works(env["EDI_DEMO_PASSWORD"]),
              "Ollama": reachable(ollama + "/api/tags")}
    for name, available in checks.items():
        print(f"{name}: {'ready' if available else 'not ready'}", flush=True)
    models = model_status(env)
    if models is None:
        print("Models: not checked because Ollama is unavailable", flush=True)
    elif models:
        print("Missing Ollama models: " + ", ".join(models), flush=True)
    else:
        print("Models: configured models are installed", flush=True)
    return checks, models


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check service availability without starting anything")
    args = parser.parse_args(argv)
    env = os.environ.copy()
    env.setdefault("EDI_DEMO_PASSWORD", "local-demo")
    # Existing Neo4j volumes keep their original credentials; this does not reset them.
    env.setdefault("EDI_NEO4J_PASSWORD", "local-demo")
    env.setdefault("NEO4J_AUTH", env.get("EDI_NEO4J_USER", "neo4j") + "/" + env["EDI_NEO4J_PASSWORD"])
    os.chdir(ROOT)
    if args.check:
        checks, models = report(env)
        return 0 if all(checks.values()) and models == [] else 1
    if os.name != "posix":
        print("Run this launcher in WSL Ubuntu.")
        return 1
    children = []
    app_children = []
    warnings = []
    try:
        for service, port, key, default in [("qdrant", 6333, "EDI_QDRANT_URL", "http://127.0.0.1:6333"), ("neo4j", 7474, "EDI_NEO4J_URL", "http://127.0.0.1:7474")]:
            if env.get(key, default).rstrip("/") == default:
                status, message = compose_start(service, port, env)
                if status == "conflict":
                    print(message)
                    return 1
                if status != "ok":
                    warnings.append(message)
        ollama_url = env.get("EDI_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        if not reachable(ollama_url + "/api/tags") and ollama_url == "http://127.0.0.1:11434":
            if port_open(11434):
                warnings.append("Port 11434 is occupied, but Ollama did not respond; the process was left untouched.")
            elif shutil.which("ollama"):
                try:
                    children.append(subprocess.Popen(["ollama", "serve"], cwd=ROOT, env=env, start_new_session=True))
                    if not wait_for(lambda: reachable(ollama_url + "/api/tags"), 15, children[-1]):
                        warnings.append("Ollama did not start. Start it separately and check the configured models.")
                except OSError:
                    warnings.append("Ollama could not be started. Start it separately and check its configuration.")
            else:
                warnings.append("Ollama is not installed or not on PATH.")
        if port_open(3000):
            if not backend_is_ours():
                print("Port 3000 is occupied by another or older backend. Stop it yourself before starting this checkout; it was left untouched.")
                return 1
            if not login_works(env["EDI_DEMO_PASSWORD"]):
                print("An existing backend is running, but it did not accept the configured demo password. Stop it yourself or set the matching EDI_DEMO_PASSWORD and retry.")
                return 1
            print("Reusing the existing project backend on port 3000.", flush=True)
        else:
            child = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "3000"], cwd=ROOT, env=env, start_new_session=True)
            children.append(child)
            app_children.append(child)
            if not wait_for(backend_is_ours, 30, child) or not login_works(env["EDI_DEMO_PASSWORD"]):
                print("Backend failed to start or accept demo sign-in.")
                return 1
        if port_open(5173):
            if not frontend_is_ours():
                print("Port 5173 belongs to another service; it was left untouched.")
                return 1
            print("Reusing an existing Knowledge Lens frontend on port 5173; confirm its API target if it was started separately.", flush=True)
        elif not shutil.which("npm"):
            warnings.append("npm was not found. Install Node.js and npm in WSL to start the frontend.")
        elif not (ROOT / "frontend" / "node_modules" / "vite").exists():
            warnings.append("Frontend dependencies are missing. Run: cd frontend && npm install")
        else:
            child = subprocess.Popen(["npm", "run", "dev", "--", "--strictPort"], cwd=ROOT / "frontend", env=env, start_new_session=True)
            children.append(child)
            app_children.append(child)
            if not wait_for(frontend_is_ours, 30, child):
                print("Frontend failed to start. Check npm output above.")
                return 1
        qdrant_url = env.get("EDI_QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
        neo4j_url = env.get("EDI_NEO4J_URL", "http://127.0.0.1:7474").rstrip("/")
        if not wait_for(lambda: reachable(qdrant_url + "/readyz"), 15):
            warnings.append("Qdrant is unavailable; semantic indexing and search will not work.")
        if not wait_for(lambda: reachable(neo4j_url + "/"), 30):
            warnings.append("Neo4j is unavailable; the graph will not work.")
        elif not graph_auth_works(env):
            warnings.append("Neo4j credentials did not work. Set EDI_NEO4J_PASSWORD to the existing database password and restart the backend; changing NEO4J_AUTH does not reset an existing volume.")
        checks, models = report(env)
        if not checks["Frontend and API proxy"]:
            warnings.append("The frontend API proxy did not reach the expected backend route; check its configuration.")
        if checks["Backend and demo sign-in"] and checks["Neo4j and authentication"] and not checks["Backend graph connection"]:
            warnings.append("The running backend cannot access Neo4j. Stop that backend yourself and restart the launcher with its matching EDI_NEO4J_PASSWORD.")
        if models:
            warnings.append("Install missing models with: " + " and ".join("ollama pull " + name for name in models))
        for warning in dict.fromkeys(warnings):
            print("WARNING: " + warning, flush=True)
        if checks["Frontend and API proxy"]:
            print("Open http://127.0.0.1:5173/ and sign in as reviewer.", flush=True)
        else:
            print("The frontend is not ready; see the warnings above. The backend may still be available at http://127.0.0.1:3000/docs.", flush=True)
        if "EDI_DEMO_PASSWORD" not in os.environ:
            print("Local demo password: local-demo", flush=True)
        else:
            print("Use the password set in EDI_DEMO_PASSWORD.", flush=True)
        print("Keep this terminal open. Ctrl+C stops only processes started by this launcher; Docker services remain running.", flush=True)
        while True:
            if any(child.poll() is not None for child in app_children):
                print("A launcher-owned process exited; check its output above.", flush=True)
                return 1
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping launcher-owned processes...", flush=True)
        return 0
    finally:
        shutdown_owned(children)


if __name__ == "__main__":
    raise SystemExit(main())
