"""Persist project processing requests for uploads and graph changes."""
import logging
import sqlite3
from backend.sources import timestamp


def init(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS processing_queue (
      project TEXT PRIMARY KEY, requested_generation INTEGER NOT NULL,
      completed_generation INTEGER NOT NULL, requested_by TEXT NOT NULL,
      updated_at TEXT NOT NULL, full_generation INTEGER NOT NULL DEFAULT 0)""")
    if "full_generation" not in {row["name"] for row in conn.execute("PRAGMA table_info(processing_queue)")}:
        try:
            conn.execute("ALTER TABLE processing_queue ADD COLUMN full_generation INTEGER NOT NULL DEFAULT 0")
            # Existing queued uploads must still receive full processing.
            conn.execute("UPDATE processing_queue SET full_generation=requested_generation")
        except sqlite3.OperationalError:
            if "full_generation" not in {row["name"] for row in conn.execute("PRAGMA table_info(processing_queue)")}:
                raise


def request(conn, project, user, kind="full"):
    if kind not in {"full", "graph"}:
        raise ValueError("Unknown processing request type")
    init(conn)
    conn.execute("""INSERT INTO processing_queue(project,requested_generation,completed_generation,requested_by,updated_at,full_generation)
      VALUES(?,1,0,?,?,?)
      ON CONFLICT(project) DO UPDATE SET requested_generation=requested_generation+1,
      requested_by=excluded.requested_by,updated_at=excluded.updated_at,
      full_generation=CASE WHEN ? THEN requested_generation+1 ELSE full_generation END""",
      (project, user, timestamp(), 1 if kind == "full" else 0, kind == "full"))


def dispatch(project):
    """Start after committing the change; keep the request if dispatch fails."""
    from backend import processing
    try:
        processing.start_queued(project)
        return "queued"
    except Exception:
        logging.getLogger(__name__).exception("Could not schedule processing for project %s", project)
        return "needs_attention"
