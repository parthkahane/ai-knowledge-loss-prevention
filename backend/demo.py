"""Create or resume an isolated, fictional Atlas exam demonstration."""
import argparse
import json
import os
import re
import secrets
import socket
import sys
import uuid
from pathlib import Path

from backend import knowledge, sources

ROOT = Path(__file__).resolve().parent.parent
DEMO_ROOT = ROOT / "data" / "exam_demos"
FIXTURES = ROOT / "data" / "demo" / "initial"
CLAIMS = {
    "release_meeting.txt": [
        ("Meera", "database rollback", "production", "performed", "Meera performed the Atlas production database rollback."),
        ("Dev", "database rollback", "production", "observed", "Dev observed the rollback."),
    ],
    "release_email.txt": [
        ("Meera", "database rollback", "production", "owns", "Meera owns the Atlas production database rollback process."),
    ],
    "deployment_guide.md": [
        ("Dev", "routine deployment", "unspecified", "performed", "Dev and Sana independently performed routine deployments."),
        ("Sana", "routine deployment", "unspecified", "performed", "Dev and Sana independently performed routine deployments."),
    ],
}


def settings(demo_id, base=DEMO_ROOT):
    if not re.fullmatch(r"[0-9a-f]{32}", demo_id):
        raise ValueError("Invalid demonstration ID")
    return {"EDI_SQLITE_PATH": str(base / demo_id / "knowledge.sqlite3"),
            "EDI_QDRANT_COLLECTION": "edi_exam_" + demo_id,
            "EDI_GRAPH_NAMESPACE": "edi_exam_" + demo_id}


def create_demo(base=DEMO_ROOT):
    base = Path(base)
    base.mkdir(parents=True, exist_ok=True)
    if base.is_symlink():
        raise ValueError("The demo directory must not be a symbolic link")
    demo_id = uuid.uuid4().hex
    folder = base / demo_id
    folder.mkdir(mode=0o700)
    env = settings(demo_id, base)
    old_path = os.environ.get("EDI_SQLITE_PATH")
    os.environ["EDI_SQLITE_PATH"] = env["EDI_SQLITE_PATH"]
    token = "exam-seed-" + secrets.token_urlsafe(24)
    sources.sessions[token] = "reviewer"
    auth = "Bearer " + token
    try:
        for filename, entries in CLAIMS.items():
            source = sources.ingest("Atlas", "exam-fixture:" + filename, filename, (FIXTURES / filename).read_bytes())
            chunks = knowledge.source_chunks("Atlas", source["source_id"], auth)
            for person, process, environment, role, quote in entries:
                matches = [chunk for chunk in chunks if quote in chunk["text"]]
                if len(matches) != 1:
                    raise ValueError(f"Fixture quote must appear in exactly one passage: {filename}")
                knowledge._manual_claim("Atlas", knowledge.ManualClaim(chunk_id=matches[0]["id"], person=person,
                    process=process, environment=environment, role=role, quote=quote,
                    comment="Pre-reviewed fictional exam fixture; not an LLM extraction."), auth, schedule=False)
            # These initial fixtures are curated instead of being passed through the model.
            # Newly uploaded sources still use the normal model extraction workflow.
            with sources.database() as conn:
                knowledge.init(conn)
                conn.execute("INSERT INTO extraction_runs VALUES(?,?,?)", (source["source_id"], source["version"], sources.timestamp()))
        knowledge.mark_critical("Atlas", knowledge.Critical(process="database rollback", environment="production"), auth)
        result = knowledge.risks("Atlas", auth)
        if len(result) != 1 or result[0]["coverage"] != "single_practitioner" or result[0]["documentation_status"] != "missing_approved_runbook":
            raise RuntimeError("Fixture risk check failed")
        (folder / "demo.json").write_text(json.dumps({"id": demo_id, "format": 1}) + "\n", encoding="utf-8")
    finally:
        sources.sessions.pop(token, None)
        if old_path is None:
            os.environ.pop("EDI_SQLITE_PATH", None)
        else:
            os.environ["EDI_SQLITE_PATH"] = old_path
    return demo_id


def validate_demo(demo_id, base=DEMO_ROOT):
    env = settings(demo_id, base)
    folder = Path(base) / demo_id
    if Path(base).is_symlink() or folder.is_symlink():
        raise ValueError("Demo directories must not be symbolic links")
    metadata = json.loads((folder / "demo.json").read_text(encoding="utf-8"))
    if metadata != {"id": demo_id, "format": 1} or not Path(env["EDI_SQLITE_PATH"]).is_file():
        raise ValueError("Demo workspace is incomplete")
    return env


def port_in_use(port):
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("new", "reset", "resume", "prepare"))
    parser.add_argument("id", nargs="?")
    args = parser.parse_args()
    if (args.action == "resume") != bool(args.id):
        parser.error("Provide a demo ID only with resume")
    if args.action != "prepare" and (port_in_use(3000) or port_in_use(5173)):
        parser.error("Ports 3000 and 5173 must be free. Stop the existing app in its own terminal first.")
    demo_id = args.id if args.action == "resume" else create_demo()
    env = validate_demo(demo_id)
    if args.action == "reset":
        print("Reset created a fresh isolated demo; previous demo workspaces remain available.", flush=True)
    print(f"Fictional exam demo ID: {demo_id}", flush=True)
    print("Initial evidence is pre-reviewed fixture data, not model output.", flush=True)
    print(f"Resume later: bash scripts/exam-demo.sh resume {demo_id}", flush=True)
    if args.action == "prepare":
        return 0
    os.environ.update(env)
    os.execv(sys.executable, [sys.executable, "-m", "backend.launcher"])


if __name__ == "__main__":
    raise SystemExit(main())
