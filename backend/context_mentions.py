"""Evidence-backed project, department, technology and decision mentions."""
import hashlib
import json
import os

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from backend.sources import authorize, database, timestamp

router = APIRouter(prefix="/api/projects/{project}")
CATEGORIES = {"project", "department", "technology", "decision"}


def init(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS context_mentions (
      id INTEGER PRIMARY KEY, project TEXT NOT NULL, source_id INTEGER NOT NULL,
      version INTEGER NOT NULL, chunk_id TEXT NOT NULL, category TEXT NOT NULL,
      name TEXT NOT NULL, quote TEXT NOT NULL, review_state TEXT NOT NULL DEFAULT 'unreviewed',
      review_revision INTEGER NOT NULL DEFAULT 0, reviewer TEXT,
      UNIQUE(chunk_id,category,name,quote),
      FOREIGN KEY(source_id,version) REFERENCES versions(source_id,version))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS context_extraction_runs (
      source_id INTEGER NOT NULL, version INTEGER NOT NULL, completed_at TEXT NOT NULL,
      PRIMARY KEY(source_id,version), FOREIGN KEY(source_id,version) REFERENCES versions(source_id,version))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS context_review_events (
      id INTEGER PRIMARY KEY, mention_id INTEGER NOT NULL REFERENCES context_mentions(id),
      revision INTEGER NOT NULL, decision TEXT NOT NULL, actor TEXT NOT NULL,
      comment TEXT NOT NULL, created_at TEXT NOT NULL)""")


def validate(item, text):
    if not isinstance(item, dict):
        raise ValueError("A context mention must be an object")
    if any(not isinstance(item.get(field), str) or not item[field].strip() for field in ("category", "name", "quote")):
        raise ValueError("A context mention is missing a category, name, or quote")
    category = item["category"].strip().casefold()
    name, quote = item["name"].strip(), item["quote"].strip()
    if category not in CATEGORIES:
        raise ValueError("Invalid context category")
    if len(name) > 200 or len(quote) < 8 or len(quote) > 1200 or quote not in text or name not in quote:
        raise ValueError("Context name and quote must appear exactly in the source passage")
    return {"category": category, "name": name, "quote": quote}


def save(conn, project, source_id, version, candidates):
    init(conn)
    for chunk_id, item in candidates:
        conn.execute("""INSERT OR IGNORE INTO context_mentions(project,source_id,version,chunk_id,category,name,quote)
          VALUES(?,?,?,?,?,?,?)""", (project, source_id, version, chunk_id, item["category"], item["name"], item["quote"]))
    conn.execute("INSERT OR IGNORE INTO context_extraction_runs VALUES(?,?,?)", (source_id, version, timestamp()))


def active(project, include_rejected=False):
    with database() as conn:
        init(conn)
        return [dict(row) for row in conn.execute("""SELECT m.*,s.filename FROM context_mentions m
          JOIN sources s ON s.id=m.source_id AND s.project=m.project
          WHERE m.project=? AND s.deleted_at IS NULL AND s.active_version=m.version
          AND (? OR m.review_state!='rejected') ORDER BY m.category,m.name,m.id""", (project, include_rejected))]


def mention_key(item):
    fields = [item[key] for key in ("project", "source_id", "version", "chunk_id", "category", "name", "quote")]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


@router.post("/sources/{source_id}/extract-context")
def extract_context(project: str, source_id: int, authorization: str | None = Header(None)):
    """Backfill context for an existing source without changing reviewed claims."""
    from backend import knowledge
    user = authorize(project, authorization)
    key = (project, source_id)
    with knowledge._extracting_guard:
        if key in knowledge._extracting:
            raise HTTPException(409, "This source is already being extracted; retry after it finishes")
        knowledge._extracting.add(key)
    try:
        with database() as conn:
            init(conn)
            source = conn.execute("SELECT active_version FROM sources WHERE id=? AND project=? AND deleted_at IS NULL", (source_id, project)).fetchone()
            if not source:
                raise HTTPException(404, "Source not found")
            version = source["active_version"]
            if conn.execute("SELECT 1 FROM context_extraction_runs WHERE source_id=? AND version=?", (source_id, version)).fetchone():
                return {"status": "already_extracted"}
            chunks = [dict(r) for r in conn.execute("SELECT id,text FROM chunks WHERE source_id=? AND version=? ORDER BY position", (source_id, version))]
        candidates, rejected = [], []
        try:
            for chunk in knowledge.complete_word_passages(chunks):
                if not chunk["text"].strip():
                    continue
                result = knowledge.model_extract(chunk["text"])
                mentions = getattr(result, "mentions", None)
                if mentions is None:
                    raise RuntimeError("The model did not return a context mentions array; retry or configure a compatible model")
                for item in mentions:
                    try:
                        candidates.append((chunk["id"], validate(item, chunk["text"])))
                    except ValueError as exc:
                        rejected.append(str(exc))
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc
        auto = os.environ.get("EDI_AUTO_GRAPH_SYNC", "1") != "0"
        with database() as conn:
            init(conn)
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute("SELECT active_version,deleted_at FROM sources WHERE id=? AND project=?", (source_id, project)).fetchone()
            if not current or current["deleted_at"] or current["active_version"] != version:
                raise HTTPException(409, "Source changed during extraction; retry")
            save(conn, project, source_id, version, candidates)
            if auto and candidates:
                from backend.processing_queue import request
                request(conn, project, user, kind="graph")
        result = {"status": "extracted", "accepted": len(candidates), "rejected": rejected}
        if auto and candidates:
            from backend.processing_queue import dispatch
            result["graph_update"] = dispatch(project)
        return result
    finally:
        with knowledge._extracting_guard:
            knowledge._extracting.discard(key)


@router.get("/context-mentions")
def list_mentions(project: str, authorization: str | None = Header(None), include_rejected: bool = False):
    authorize(project, authorization)
    return active(project, include_rejected)


class Review(BaseModel):
    decision: str
    expected_revision: int = Field(ge=0)
    comment: str = Field(default="", max_length=2000)


@router.put("/context-mentions/{mention_id}/review")
def review_mention(project: str, mention_id: int, body: Review, authorization: str | None = Header(None)):
    from backend.knowledge import require_reviewer
    user = require_reviewer(project, authorization)
    if body.decision not in {"accepted", "rejected"}:
        raise HTTPException(422, "Decision must be accepted or rejected")
    if body.decision == "rejected" and not body.comment.strip():
        raise HTTPException(422, "A rejection reason is required")
    auto = os.environ.get("EDI_AUTO_GRAPH_SYNC", "1") != "0"
    with database() as conn:
        init(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("""SELECT m.* FROM context_mentions m JOIN sources s ON s.id=m.source_id AND s.project=m.project
          WHERE m.id=? AND m.project=? AND s.deleted_at IS NULL AND s.active_version=m.version""", (mention_id, project)).fetchone()
        if not row:
            raise HTTPException(404, "Active context mention not found")
        if row["review_revision"] != body.expected_revision:
            raise HTTPException(409, "Mention changed during review; refresh")
        revision = row["review_revision"] + 1
        conn.execute("UPDATE context_mentions SET review_state=?,review_revision=?,reviewer=? WHERE id=?", (body.decision, revision, user, mention_id))
        conn.execute("INSERT INTO context_review_events(mention_id,revision,decision,actor,comment,created_at) VALUES(?,?,?,?,?,?)", (mention_id, revision, body.decision, user, body.comment.strip(), timestamp()))
        if auto:
            from backend.processing_queue import request
            request(conn, project, user, kind="graph")
    if auto:
        from backend.processing_queue import dispatch
        status = dispatch(project)
    else:
        status = "manual"
    return {"id": mention_id, "review_state": body.decision, "review_revision": revision, "graph_update": status}


@router.get("/context-mentions/{mention_id}/history")
def mention_history(project: str, mention_id: int, authorization: str | None = Header(None)):
    authorize(project, authorization)
    with database() as conn:
        init(conn)
        if not conn.execute("SELECT 1 FROM context_mentions WHERE id=? AND project=?", (mention_id, project)).fetchone():
            raise HTTPException(404, "Context mention not found")
        return [dict(r) for r in conn.execute("SELECT revision,decision,actor,comment,created_at FROM context_review_events WHERE mention_id=? ORDER BY revision DESC", (mention_id,))]
