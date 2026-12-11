"""Project-scoped, retryable orchestration of the existing processing steps.

The launcher runs one backend worker. Jobs are recorded in SQLite; an interrupted
job is identified on the next request after a backend restart and can be retried.
"""
import json
import logging
import os
import secrets
import sqlite3
import threading
import uuid

from fastapi import APIRouter, Header, HTTPException

from backend import graph, knowledge, processing_queue, retrieval, sources
from backend.sources import authorize, database, timestamp

router = APIRouter(prefix="/api/projects/{project}/processing")
INSTANCE_ID = f"{os.getpid()}:{uuid.uuid4().hex}"


def init(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS processing_jobs (
      id TEXT PRIMARY KEY, project TEXT NOT NULL, owner TEXT NOT NULL,
      requested_by TEXT NOT NULL, status TEXT NOT NULL, stage TEXT NOT NULL,
      completed_sources INTEGER NOT NULL, total_sources INTEGER NOT NULL,
      result_json TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS processing_one_active_per_project
      ON processing_jobs(project) WHERE status='running'""")
    if "request_generation" not in {row["name"] for row in conn.execute("PRAGMA table_info(processing_jobs)")}:
        try:
            conn.execute("ALTER TABLE processing_jobs ADD COLUMN request_generation INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            if "request_generation" not in {row["name"] for row in conn.execute("PRAGMA table_info(processing_jobs)")}:
                raise
    if "mode" not in {row["name"] for row in conn.execute("PRAGMA table_info(processing_jobs)")}:
        try:
            conn.execute("ALTER TABLE processing_jobs ADD COLUMN mode TEXT NOT NULL DEFAULT 'full'")
        except sqlite3.OperationalError:
            if "mode" not in {row["name"] for row in conn.execute("PRAGMA table_info(processing_jobs)")}:
                raise
    processing_queue.init(conn)


def owner_alive(owner):
    """Do not interrupt a job owned by another still-running local process."""
    try:
        pid_text, _ = owner.split(":", 1)
        pid = int(pid_text)
        if pid <= 0:
            return True
    except (TypeError, ValueError):
        return True  # Unknown owners are never interrupted automatically.
    if os.name != "posix":
        return True  # Conservative fallback for unsupported hosts.
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True


def recover_interrupted(conn, project):
    rows = conn.execute("SELECT id,owner FROM processing_jobs WHERE project=? AND status='running' AND owner!=?", (project, INSTANCE_ID)).fetchall()
    for row in rows:
        if not owner_alive(row["owner"]):
            conn.execute("""UPDATE processing_jobs SET status='interrupted',stage='interrupted',updated_at=?
              WHERE id=? AND project=? AND status='running' AND owner=?""", (timestamp(), row["id"], project, row["owner"]))


def pack(row):
    if row is None:
        return None
    data = dict(row)
    data.pop("owner", None)
    data["result"] = json.loads(data.pop("result_json"))
    return data


def update_job(job_id, *, stage, completed, total, result, status="running", advance=True):
    with database() as conn:
        init(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT project,request_generation FROM processing_jobs WHERE id=? AND owner=? AND status='running'", (job_id, INSTANCE_ID)).fetchone()
        updated = conn.execute("""UPDATE processing_jobs SET stage=?,completed_sources=?,total_sources=?,result_json=?,status=?,updated_at=?
          WHERE id=? AND owner=? AND status='running'""", (stage, completed, total, json.dumps(result, ensure_ascii=False), status, timestamp(), job_id, INSTANCE_ID))
        if updated.rowcount and row and status != "running" and advance:
            conn.execute("""UPDATE processing_queue SET completed_generation=MAX(completed_generation,?),updated_at=?
              WHERE project=?""", (row["request_generation"], timestamp(), row["project"]))


def snapshot(project):
    with database() as conn:
        return [dict(row) for row in conn.execute("SELECT id,filename,active_version,pending_version FROM sources WHERE project=? AND deleted_at IS NULL ORDER BY id", (project,))]


def run_job(job_id, project, authorization, cleanup_token=None):
    result = {"sources": [], "index": None, "graph": None, "errors": []}
    completed = total = 0
    try:
        with database() as conn:
            init(conn)
            mode = conn.execute("SELECT mode FROM processing_jobs WHERE id=?", (job_id,)).fetchone()["mode"]
        if mode == "full":
            update_job(job_id, stage="indexing", completed=0, total=0, result=result)
            try:
                result["index"] = retrieval.index_project(project)
            except Exception:
                result["errors"].append("Search indexing failed. Check Qdrant and the Ollama embedding model, then retry. Pending replacements remain inactive.")
            initial = snapshot(project)
            if any(source["pending_version"] is not None for source in initial):
                result["errors"].append("Some replacements are still waiting for indexing; run processing again.")
            total = len(initial)
            update_job(job_id, stage="extracting", completed=0, total=total, result=result)
            for source in initial:
                try:
                    outcome = knowledge.extract(project, source["id"], authorization)
                    item = {"filename": source["filename"], "version": source["active_version"], **outcome}
                    result["sources"].append(item)
                    if outcome.get("rejected"):
                        result["errors"].append(f"{source['filename']}: some model claims failed quote or format validation; review the source.")
                    if outcome.get("context_rejected"):
                        result["errors"].append(f"{source['filename']}: some topic mentions were unavailable or failed validation; review the source.")
                except HTTPException as exc:
                    result["sources"].append({"filename": source["filename"], "version": source["active_version"], "status": "failed"})
                    result["errors"].append(f"{source['filename']}: {exc.detail}")
                except Exception:
                    result["sources"].append({"filename": source["filename"], "version": source["active_version"], "status": "failed"})
                    result["errors"].append(f"{source['filename']}: extraction failed unexpectedly; retry and inspect backend logs.")
                completed += 1
                update_job(job_id, stage="extracting", completed=completed, total=total, result=result)
        else:
            initial = snapshot(project)

        update_job(job_id, stage="syncing_graph", completed=completed, total=total, result=result)
        try:
            count, changed = graph.sync_project(project, authorization)
            result["graph"] = {"claims": count}
            if changed:
                result["errors"].append("Evidence changed during graph synchronization; run processing again.")
        except Exception:
            result["errors"].append("Graph synchronization failed. Check Neo4j and its credentials, then retry.")
        if initial != snapshot(project):
            result["errors"].append("Sources changed during processing; run processing again for the latest versions.")
        status = "completed_with_errors" if result["errors"] else "completed"
        update_job(job_id, stage="finished", completed=completed, total=total, result=result, status=status)
    except Exception:
        result["errors"].append("Processing stopped unexpectedly. Check backend logs and retry.")
        update_job(job_id, stage="failed", completed=completed, total=total, result=result, status="failed")
    finally:
        if cleanup_token:
            sources.sessions.pop(cleanup_token, None)
        try:
            start_queued(project)
        except Exception:
            # A durable pending request can be recovered on restart.
            logging.getLogger(__name__).exception("Could not start queued processing for project %s", project)


@router.get("")
def latest_job(project: str, authorization: str | None = Header(None)):
    authorize(project, authorization)
    with database() as conn:
        init(conn)
        conn.execute("BEGIN IMMEDIATE")
        recover_interrupted(conn, project)
        row = conn.execute("SELECT * FROM processing_jobs WHERE project=? ORDER BY created_at DESC LIMIT 1", (project,)).fetchone()
        queue = conn.execute("SELECT requested_generation,completed_generation FROM processing_queue WHERE project=?", (project,)).fetchone()
        covered = row["request_generation"] if row and row["status"] == "running" else queue["completed_generation"] if queue else 0
        return {"job": pack(row), "pending_followup": bool(queue and queue["requested_generation"] > covered)}


@router.post("")
def start_job(project: str, authorization: str | None = Header(None)):
    return _start_job(project, authorization)


def _start_job(project, authorization, cleanup_token=None, automatic=False):
    user = authorize(project, authorization)
    with database() as conn:
        init(conn)
        conn.execute("BEGIN IMMEDIATE")
        recover_interrupted(conn, project)
        running = conn.execute("SELECT * FROM processing_jobs WHERE project=? AND status='running'", (project,)).fetchone()
        if running:
            return {"job": pack(running), "already_running": True}
        job_id = uuid.uuid4().hex
        stamp = timestamp()
        queue = conn.execute("SELECT requested_generation,completed_generation,full_generation FROM processing_queue WHERE project=?", (project,)).fetchone()
        generation = queue["requested_generation"] if queue else 0
        mode = "graph" if automatic and queue and queue["full_generation"] <= queue["completed_generation"] else "full"
        conn.execute("""INSERT INTO processing_jobs(id,project,owner,requested_by,status,stage,completed_sources,total_sources,result_json,created_at,updated_at,request_generation,mode)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", (job_id, project, INSTANCE_ID, user, "running", "queued", 0, 0, "{}", stamp, stamp, generation, mode))
    try:
        threading.Thread(target=run_job, args=(job_id, project, authorization, cleanup_token), daemon=True, name=f"processing-{job_id[:8]}").start()
    except RuntimeError:
        update_job(job_id, stage="failed", completed=0, total=0, result={"errors": ["Could not start the worker; retry."]}, status="failed", advance=False)
        raise HTTPException(503, "Could not start processing")
    with database() as conn:
        init(conn)
        return {"job": pack(conn.execute("SELECT * FROM processing_jobs WHERE id=?", (job_id,)).fetchone()), "already_running": False}


def start_queued(project):
    """Start a pending upload request, or let the current job finish first."""
    with database() as conn:
        init(conn)
        row = conn.execute("SELECT * FROM processing_queue WHERE project=? AND requested_generation>completed_generation", (project,)).fetchone()
        if not row:
            return None
        user = row["requested_by"]
    if project not in sources.project_roles(user):
        raise RuntimeError("The requesting user no longer has access to the project")
    token = "internal-" + secrets.token_urlsafe(32)
    sources.sessions[token] = user
    try:
        result = _start_job(project, "Bearer " + token, token, automatic=True)
    except Exception:
        sources.sessions.pop(token, None)
        raise
    if result["already_running"]:
        sources.sessions.pop(token, None)
    return result


def recover_queued():
    with database() as conn:
        init(conn)
        projects = [r["project"] for r in conn.execute("SELECT project FROM processing_queue WHERE requested_generation>completed_generation")]
    for project in projects:
        try:
            start_queued(project)
        except Exception:
            # A subsequent upload, manual retry, or restart can retry the request.
            logging.getLogger(__name__).exception("Could not recover queued processing for project %s", project)
