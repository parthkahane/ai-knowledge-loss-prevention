"""Evidence validation, locally configurable extraction, and risk rules."""
import json
import os
import re
import sqlite3
import threading
import urllib.error
import urllib.request

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from backend.sources import authorize, database, timestamp, project_roles

router = APIRouter(prefix="/api/projects/{project}")
ROLES = {"performed", "owns", "observed", "reviewed", "documents"}
_extracting = set()
_extracting_guard = threading.Lock()


class ExtractedClaims(list):
    """List-compatible model result with separately validated context mentions."""
    def __init__(self, claims, mentions):
        super().__init__(claims)
        self.mentions = mentions


def init(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS claims (
      id INTEGER PRIMARY KEY, project TEXT NOT NULL, source_id INTEGER NOT NULL,
      version INTEGER NOT NULL, chunk_id TEXT NOT NULL, person TEXT NOT NULL,
      process TEXT NOT NULL, environment TEXT NOT NULL, role TEXT NOT NULL,
      quote TEXT NOT NULL, UNIQUE(chunk_id,person,process,environment,role,quote));
    CREATE TABLE IF NOT EXISTS critical_processes (
      project TEXT NOT NULL, process TEXT NOT NULL, environment TEXT NOT NULL,
      created_by TEXT NOT NULL, created_at TEXT NOT NULL,
      PRIMARY KEY(project,process,environment));
    CREATE TABLE IF NOT EXISTS risk_badges (
      id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL,
      process TEXT NOT NULL, environment TEXT NOT NULL,
      UNIQUE(project,process,environment));
    CREATE TABLE IF NOT EXISTS extraction_runs (
      source_id INTEGER NOT NULL, version INTEGER NOT NULL, completed_at TEXT NOT NULL,
      PRIMARY KEY(source_id,version));
    CREATE TABLE IF NOT EXISTS claim_review_state (
      claim_id INTEGER PRIMARY KEY REFERENCES claims(id), state TEXT NOT NULL,
      revision INTEGER NOT NULL, reviewer TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS claim_review_events (
      id INTEGER PRIMARY KEY, claim_id INTEGER NOT NULL REFERENCES claims(id),
      revision INTEGER NOT NULL, action TEXT NOT NULL, actor TEXT NOT NULL,
      before_json TEXT, after_json TEXT NOT NULL, comment TEXT NOT NULL, created_at TEXT NOT NULL);
    """)


def clean(value):
    return " ".join(value.split())


def complete_word_passages(chunks):
    """Hide partial boundary words from extraction in previously stored passages."""
    for index, chunk in enumerate(chunks):
        text = chunk["text"]
        if index and text and chunks[index - 1]["text"] and text[0].isalnum() and chunks[index - 1]["text"][-1].isalnum():
            while text and text[0].isalnum():
                text = text[1:]
        if index + 1 < len(chunks) and text and chunks[index + 1]["text"] and text[-1].isalnum() and chunks[index + 1]["text"][0].isalnum():
            while text and text[-1].isalnum():
                text = text[:-1]
        yield {**chunk, "text": text}


def validate_claim(item, chunk):
    if not isinstance(item, dict):
        raise ValueError("Every claim must be an object")
    fields = ("person", "process", "environment", "role", "quote")
    if any(not isinstance(item.get(x), str) or not item[x].strip() for x in fields):
        raise ValueError("A claim is missing a required text field")
    result = {x: clean(item[x]) for x in fields[:-1]}
    result["quote"] = item["quote"].strip()
    result["role"] = result["role"].lower()
    if result["person"].casefold() in {"team", "the team", "a team", "staff", "the staff", "everyone", "someone", "the group", "group", "we", "they", "he", "she"}:
        raise ValueError("A group or pronoun is not an identified person")
    if result["role"] not in ROLES:
        raise ValueError("Invalid role")
    if result["quote"] not in chunk:
        raise ValueError("Quote must exactly match the source passage")
    name, quote = result["person"], result["quote"]
    if name.casefold() in quote.casefold() and not re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", quote, re.IGNORECASE):
        raise ValueError("Person name is only part of a word in the source quote")
    if len(result["quote"]) < 8:
        raise ValueError("Quote is too short to establish evidence")
    return result


def model_extract(text):
    model = os.getenv("EDI_OLLAMA_MODEL", "qwen3:8b")
    prompt = ("Extract only explicitly supported relationships. Return a JSON object with claims and mentions arrays. "
              "Each claim must contain person, process, environment, role, quote. "
              "Role must be performed, owns, observed, reviewed, or documents. "
              "Separate an explicitly named environment from the process: when text says production, "
              "staging, development, or testing, put that word in environment, not process. "
              "Use environment 'unspecified' only if the source does not identify one for that relationship. "
              "Use the process name without the environment word; do not invent a process or environment. "
              "For each person, quote must be an exact substring supporting that person's role. "
              "Never turn an observer, owner, or reviewer into a performer. Use named individual people only, never teams or pronouns. Omit unsupported claims. "
              "Also extract explicitly mentioned projects, departments, technologies and decisions as mentions. "
              "Each mention must have category (project, department, technology, or decision), name, and quote. "
              "The name must occur exactly inside the exact source quote. Do not infer relationships or invent names. "
              "Use an empty mentions array when none are explicit. "
              "Example source: Riya performed the staging cache recovery. Omar observed the staging cache recovery. The Platform department uses Redis. The team decided to document recovery.\n"
              'Example JSON: {"claims":[{"person":"Riya","process":"cache recovery","environment":"staging",'
              '"role":"performed","quote":"Riya performed the staging cache recovery."},'
              '{"person":"Omar","process":"cache recovery","environment":"staging",'
              '"role":"observed","quote":"Omar observed the staging cache recovery."}],'
              '"mentions":[{"category":"department","name":"Platform","quote":"The Platform department uses Redis."},'
              '{"category":"technology","name":"Redis","quote":"The Platform department uses Redis."},'
              '{"category":"decision","name":"decided to document recovery","quote":"The team decided to document recovery."}]}\nSOURCE:\n' + text)
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json", "think": False}).encode()
    request = urllib.request.Request(os.getenv("EDI_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/") + "/api/generate", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            output = json.load(response)
        result = json.loads(output["response"])
        if not isinstance(result, dict) or not isinstance(result.get("claims"), list):
            raise ValueError("Model did not return a claims array")
        mentions = result.get("mentions")
        if mentions is not None and not isinstance(mentions, list):
            raise ValueError("Model mentions must be an array")
        return ExtractedClaims(result["claims"], mentions)
    except (OSError, ValueError, KeyError) as exc:
        raise RuntimeError(f"Extraction model unavailable or returned invalid JSON: {exc}") from exc


@router.post("/sources/{source_id}/extract")
def extract(project: str, source_id: int, authorization: str | None = Header(None)):
    authorize(project, authorization)
    key = (project, source_id)
    with _extracting_guard:
        if key in _extracting:
            raise HTTPException(409, "This source is already being extracted; retry after it finishes")
        _extracting.add(key)
    try:
        return extract_active_source(project, source_id)
    finally:
        with _extracting_guard:
            _extracting.discard(key)


def extract_active_source(project, source_id):
    with database() as conn:
        init(conn)
        source = conn.execute("SELECT * FROM sources WHERE id=? AND project=? AND deleted_at IS NULL", (source_id, project)).fetchone()
        if not source:
            raise HTTPException(404, "Source not found")
        version = source["active_version"]
        chunks = [dict(r) for r in conn.execute("SELECT * FROM chunks WHERE source_id=? AND version=? ORDER BY position", (source_id, version))]
        if conn.execute("SELECT 1 FROM extraction_runs WHERE source_id=? AND version=?", (source_id, version)).fetchone():
            return {"status": "already_extracted"}
    accepted, rejected, context_candidates, context_rejected = [], [], [], []
    context_complete = True
    try:
        for chunk in complete_word_passages(chunks):
            if not chunk["text"].strip():
                continue
            extracted = model_extract(chunk["text"])
            for candidate in extracted:
                try:
                    accepted.append((chunk["id"], validate_claim(candidate, chunk["text"])))
                except ValueError as exc:
                    rejected.append(str(exc))
            mentions = getattr(extracted, "mentions", None)
            if mentions is None:
                context_complete = False
                if hasattr(extracted, "mentions"):
                    context_rejected.append("The model omitted context mentions; use Find topics to retry.")
            else:
                from backend.context_mentions import validate as validate_context
                for mention in mentions:
                    try:
                        context_candidates.append((chunk["id"], validate_context(mention, chunk["text"])))
                    except ValueError as exc:
                        context_rejected.append(str(exc))
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    with database() as conn:
        init(conn)
        current = conn.execute("SELECT active_version,deleted_at FROM sources WHERE id=? AND project=?", (source_id, project)).fetchone()
        if not current or current["deleted_at"] or current["active_version"] != version:
            raise HTTPException(409, "Source changed during extraction; retry")
        for chunk_id, item in accepted:
            conn.execute("INSERT OR IGNORE INTO claims(project,source_id,version,chunk_id,person,process,environment,role,quote) VALUES(?,?,?,?,?,?,?,?,?)", (project, source_id, version, chunk_id, item["person"], item["process"], item["environment"], item["role"], item["quote"]))
        if context_complete:
            from backend.context_mentions import save as save_context
            save_context(conn, project, source_id, version, context_candidates)
        conn.execute("INSERT OR IGNORE INTO extraction_runs VALUES(?,?,?)", (source_id, version, timestamp()))
    return {"status": "extracted", "accepted": len(accepted), "rejected": rejected,
            "context_accepted": len(context_candidates) if context_complete else 0,
            "context_rejected": context_rejected, "context_complete": context_complete}


@router.get("/claims")
def claims(project: str, authorization: str | None = Header(None), include_rejected: bool = False):
    authorize(project, authorization)
    with database() as conn:
        init(conn)
        return [dict(row) for row in conn.execute("""SELECT c.*,s.filename,COALESCE(r.state,'unreviewed') AS review_state,
          COALESCE(r.revision,0) AS review_revision,r.reviewer AS reviewer
          FROM claims c JOIN sources s ON s.id=c.source_id LEFT JOIN claim_review_state r ON r.claim_id=c.id
          WHERE c.project=? AND s.deleted_at IS NULL AND s.active_version=c.version
          AND (? OR COALESCE(r.state,'unreviewed')!='rejected') ORDER BY c.process,c.person""", (project, include_rejected))]


class ClaimFields(BaseModel):
    person: str = Field(min_length=1, max_length=200)
    process: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)
    role: str = Field(min_length=1, max_length=30)
    quote: str = Field(min_length=8, max_length=1200)


class ReviewClaim(ClaimFields):
    decision: str
    expected_revision: int = Field(ge=0)
    comment: str = Field(default="", max_length=2000)


class ManualClaim(ClaimFields):
    chunk_id: str = Field(min_length=1, max_length=100)
    comment: str = Field(default="", max_length=2000)


def require_reviewer(project, authorization):
    user = authorize(project, authorization)
    if project_roles(user).get(project) != "reviewer":
        raise HTTPException(403, "Reviewer permission required")
    return user


def active_chunk(conn, project, chunk_id):
    row = conn.execute("""SELECT c.*,s.project FROM chunks c JOIN sources s ON s.id=c.source_id
      WHERE c.id=? AND s.project=? AND s.deleted_at IS NULL AND s.active_version=c.version""", (chunk_id, project)).fetchone()
    if not row:
        raise HTTPException(404, "Active passage not found")
    return row


def checked_fields(body, text):
    try:
        return validate_claim(body.model_dump(), text)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def save_review(conn, claim_id, revision, state, actor, before, after, comment, action):
    stamp = timestamp()
    conn.execute("""INSERT INTO claim_review_state(claim_id,state,revision,reviewer,updated_at) VALUES(?,?,?,?,?)
      ON CONFLICT(claim_id) DO UPDATE SET state=excluded.state,revision=excluded.revision,reviewer=excluded.reviewer,updated_at=excluded.updated_at""", (claim_id, state, revision, actor, stamp))
    conn.execute("INSERT INTO claim_review_events(claim_id,revision,action,actor,before_json,after_json,comment,created_at) VALUES(?,?,?,?,?,?,?,?)",
                 (claim_id, revision, action, actor, json.dumps(before, ensure_ascii=False) if before else None, json.dumps(after, ensure_ascii=False), comment, stamp))


@router.get("/sources/{source_id}/chunks")
def source_chunks(project: str, source_id: int, authorization: str | None = Header(None)):
    authorize(project, authorization)
    with database() as conn:
        row = conn.execute("SELECT active_version FROM sources WHERE id=? AND project=? AND deleted_at IS NULL", (source_id, project)).fetchone()
        if not row:
            raise HTTPException(404, "Source not found")
        return [dict(r) for r in conn.execute("SELECT id,text,version FROM chunks WHERE source_id=? AND version=? ORDER BY position", (source_id, row["active_version"]))]


@router.post("/claims/manual")
def manual_claim(project: str, body: ManualClaim, authorization: str | None = Header(None)):
    return _manual_claim(project, body, authorization)


def _manual_claim(project, body, authorization, schedule=True):
    actor = require_reviewer(project, authorization)
    auto = schedule and os.environ.get("EDI_AUTO_GRAPH_SYNC", "1") != "0"
    try:
        with database() as conn:
            init(conn)
            conn.execute("BEGIN IMMEDIATE")
            chunk = active_chunk(conn, project, body.chunk_id)
            item = checked_fields(body, chunk["text"])
            row = conn.execute("INSERT INTO claims(project,source_id,version,chunk_id,person,process,environment,role,quote) VALUES(?,?,?,?,?,?,?,?,?)", (project, chunk["source_id"], chunk["version"], body.chunk_id, item["person"], item["process"], item["environment"], item["role"], item["quote"]))
            claim_id = row.lastrowid
            save_review(conn, claim_id, 1, "accepted", actor, None, item, body.comment.strip(), "manual_add")
            if auto:
                from backend.processing_queue import request
                request(conn, project, actor, kind="graph")
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "This exact claim already exists") from exc
    result = {"id": claim_id, "review_state": "accepted", "review_revision": 1}
    if auto:
        from backend.processing_queue import dispatch
        result["graph_update"] = dispatch(project)
    elif schedule:
        result["graph_update"] = "manual"
    return result


@router.put("/claims/{claim_id}/review")
def review_claim(project: str, claim_id: int, body: ReviewClaim, authorization: str | None = Header(None)):
    actor = require_reviewer(project, authorization)
    auto = os.environ.get("EDI_AUTO_GRAPH_SYNC", "1") != "0"
    if body.decision not in {"accepted", "rejected"}:
        raise HTTPException(422, "Decision must be accepted or rejected")
    if body.decision == "rejected" and not body.comment.strip():
        raise HTTPException(422, "A rejection reason is required")
    try:
        with database() as conn:
            init(conn)
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("""SELECT c.*,COALESCE(r.state,'unreviewed') AS review_state,COALESCE(r.revision,0) AS review_revision
              FROM claims c LEFT JOIN claim_review_state r ON r.claim_id=c.id
              JOIN sources s ON s.id=c.source_id AND s.project=c.project
              WHERE c.id=? AND c.project=? AND s.deleted_at IS NULL AND s.active_version=c.version""", (claim_id, project)).fetchone()
            if not row:
                raise HTTPException(404, "Active claim not found")
            if row["review_revision"] != body.expected_revision:
                raise HTTPException(409, "Claim changed during review; refresh and try again")
            chunk = active_chunk(conn, project, row["chunk_id"])
            item = checked_fields(body, chunk["text"])
            before = {key: row[key] for key in ("person", "process", "environment", "role", "quote", "review_state")}
            conn.execute("UPDATE claims SET person=?,process=?,environment=?,role=?,quote=? WHERE id=? AND project=?", (item["person"], item["process"], item["environment"], item["role"], item["quote"], claim_id, project))
            revision = row["review_revision"] + 1
            save_review(conn, claim_id, revision, body.decision, actor, before, {**item, "review_state": body.decision}, body.comment.strip(), "review")
            if auto:
                from backend.processing_queue import request
                request(conn, project, actor, kind="graph")
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "This exact claim already exists") from exc
    result = {"id": claim_id, "review_state": body.decision, "review_revision": revision}
    if auto:
        from backend.processing_queue import dispatch
        result["graph_update"] = dispatch(project)
    else:
        result["graph_update"] = "manual"
    return result


@router.get("/claims/{claim_id}/history")
def claim_history(project: str, claim_id: int, authorization: str | None = Header(None)):
    authorize(project, authorization)
    with database() as conn:
        init(conn)
        if not conn.execute("SELECT 1 FROM claims WHERE id=? AND project=?", (claim_id, project)).fetchone():
            raise HTTPException(404, "Claim not found")
        rows = conn.execute("SELECT revision,action,actor,before_json,after_json,comment,created_at FROM claim_review_events WHERE claim_id=? ORDER BY revision DESC", (claim_id,)).fetchall()
        return [{**dict(row), "before": json.loads(row["before_json"]) if row["before_json"] else None, "after": json.loads(row["after_json"])} for row in rows]


class Critical(BaseModel):
    process: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)


@router.post("/critical-processes")
def mark_critical(project: str, body: Critical, authorization: str | None = Header(None)):
    user = authorize(project, authorization)
    if project_roles(user).get(project) != "reviewer":
        raise HTTPException(403, "Reviewer permission required")
    with database() as conn:
        init(conn)
        process, environment = clean(body.process).casefold(), clean(body.environment).casefold()
        conn.execute("INSERT OR IGNORE INTO critical_processes VALUES(?,?,?,?,?)", (project, process, environment, user, timestamp()))
        conn.execute("""INSERT OR IGNORE INTO risk_badges(project,process,environment)
          SELECT ?,?,? WHERE NOT EXISTS (
            SELECT 1 FROM risk_badges WHERE project=? AND process=? AND environment=?)""",
          (project, process, environment, project, process, environment))
    return {"status": "critical"}


@router.get("/risks")
def risks(project: str, authorization: str | None = Header(None)):
    active = claims(project, authorization)
    with database() as conn:
        init(conn)
        from backend.documentation import init as init_docs
        init_docs(conn)
        conn.execute("""INSERT OR IGNORE INTO risk_badges(project,process,environment)
          SELECT c.project,c.process,c.environment FROM critical_processes c
          WHERE c.project=? AND NOT EXISTS (SELECT 1 FROM risk_badges b
            WHERE b.project=c.project AND b.process=c.process AND b.environment=c.environment)
          ORDER BY c.created_at, c.rowid""", (project,))
        processes = [dict(row) for row in conn.execute("""SELECT c.*,b.id AS badge_id
          FROM critical_processes c JOIN risk_badges b
          ON b.project=c.project AND b.process=c.process AND b.environment=c.environment
          WHERE c.project=?""", (project,))]
        approved = {(row["process"], row["environment"]) for row in conn.execute("""SELECT r.process,r.environment
          FROM runbooks r WHERE r.project=? AND r.state='approved' AND NOT EXISTS (
            SELECT 1 FROM runbook_source_snapshots rs LEFT JOIN sources s ON s.id=rs.source_id AND s.project=r.project
            WHERE rs.runbook_id=r.id AND (s.id IS NULL OR s.deleted_at IS NOT NULL
              OR s.active_version!=rs.version OR s.pending_version IS NOT NULL))""", (project,))}
    output = []
    for process in processes:
        evidence = [c for c in active if clean(c["process"]).casefold() == process["process"] and clean(c["environment"]).casefold() == process["environment"]]
        practitioners = {clean(c["person"]).casefold() for c in evidence if c["role"] == "performed"}
        coverage = "unknown" if not practitioners else "single_practitioner" if len(practitioners) == 1 else "multiple_practitioners"
        output.append({**process, "practitioner_count": len(practitioners), "coverage": coverage, "unreviewed_evidence_count": sum(c["review_state"] == "unreviewed" for c in evidence), "documentation_status": "approved" if (process["process"], process["environment"]) in approved else "missing_approved_runbook", "evidence": evidence,
                       "follow_up": "Confirm practitioners and capture a handover" if len(practitioners) < 2 else "Keep evidence current"})
    return output
