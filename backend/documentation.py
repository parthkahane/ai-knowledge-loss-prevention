"""Project-scoped documentation drafts and explicit review history."""
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from backend.sources import authorize, database, timestamp, project_roles
from backend.knowledge import clean, claims

router = APIRouter(prefix="/api/projects/{project}/documentation")


def init(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS runbooks (
      id INTEGER PRIMARY KEY, project TEXT NOT NULL, process TEXT NOT NULL,
      environment TEXT NOT NULL, state TEXT NOT NULL, current_version INTEGER NOT NULL,
      created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS runbook_versions (
      runbook_id INTEGER NOT NULL, version INTEGER NOT NULL, content TEXT NOT NULL,
      author TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(runbook_id,version),
      FOREIGN KEY(runbook_id) REFERENCES runbooks(id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS runbook_events (
      id INTEGER PRIMARY KEY, runbook_id INTEGER NOT NULL, version INTEGER NOT NULL,
      action TEXT NOT NULL, actor TEXT NOT NULL, comment TEXT NOT NULL, created_at TEXT NOT NULL,
      FOREIGN KEY(runbook_id) REFERENCES runbooks(id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS runbook_source_snapshots (
      runbook_id INTEGER NOT NULL, source_id INTEGER NOT NULL, version INTEGER NOT NULL,
      PRIMARY KEY(runbook_id,source_id,version),
      FOREIGN KEY(runbook_id) REFERENCES runbooks(id),
      FOREIGN KEY(source_id,version) REFERENCES versions(source_id,version))""")


class NewDraft(BaseModel):
    process: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)


class EditDraft(BaseModel):
    content: str = Field(min_length=1, max_length=30000)
    expected_version: int = Field(ge=1)


class ReviewAction(BaseModel):
    expected_version: int = Field(ge=1)
    comment: str = Field(default="", max_length=2000)


class AttachSource(BaseModel):
    source_id: int = Field(ge=1)
    expected_version: int = Field(ge=1)


def get_runbook(conn, project, runbook_id):
    row = conn.execute("SELECT r.*,v.content FROM runbooks r JOIN runbook_versions v ON v.runbook_id=r.id AND v.version=r.current_version WHERE r.id=? AND r.project=? AND r.state!='deleted'", (runbook_id, project)).fetchone()
    if not row:
        raise HTTPException(404, "Runbook not found")
    return row


def event(conn, runbook_id, version, action, user, comment=""):
    conn.execute("INSERT INTO runbook_events(runbook_id,version,action,actor,comment,created_at) VALUES(?,?,?,?,?,?)", (runbook_id, version, action, user, comment, timestamp()))


@router.get("")
def list_runbooks(project: str, authorization: str | None = Header(None)):
    authorize(project, authorization)
    with database() as conn:
        init(conn)
        return [dict(r) for r in conn.execute("SELECT * FROM runbooks WHERE project=? AND state!='deleted' ORDER BY updated_at DESC,id DESC", (project,))]


@router.delete("/{runbook_id}")
def delete_runbook(project: str, runbook_id: int, expected_version: int, expected_state: str, authorization: str | None = Header(None)):
    user = authorize(project, authorization)
    if project_roles(user).get(project) != "reviewer":
        raise HTTPException(403, "Reviewer permission required")
    with database() as conn:
        init(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = get_runbook(conn, project, runbook_id)
        if row["current_version"] != expected_version or row["state"] != expected_state:
            raise HTTPException(409, "Runbook changed; refresh before deleting")
        conn.execute("UPDATE runbooks SET state='deleted',updated_at=? WHERE id=? AND project=?", (timestamp(), runbook_id, project))
        event(conn, runbook_id, row["current_version"], "deleted", user)
    return {"status": "deleted"}


@router.post("")
def create_draft(project: str, body: NewDraft, authorization: str | None = Header(None)):
    user = authorize(project, authorization)
    process, environment = clean(body.process).casefold(), clean(body.environment).casefold()
    if not process or not environment:
        raise HTTPException(422, "Process and environment cannot be blank")
    evidence = [c for c in claims(project, authorization) if clean(c["process"]).casefold() == process and clean(c["environment"]).casefold() == environment]
    practitioners = sorted({c["person"] for c in evidence if c["role"] == "performed"})
    quotes = "\n".join(f'- {c["person"]} ({c["role"]}): "{c["quote"]}" [{c["filename"]}, version {c["version"]}, passage {c["chunk_id"]}]' for c in evidence)
    content = (f"# {process.title()} — {environment}\n\n## Purpose\nPreserve knowledge about {process} in {environment}.\n\n"
               f"## Known practitioners\n{', '.join(practitioners) if practitioners else 'No practitioners confirmed in active evidence.'}\n\n"
               f"## Supporting evidence\n{quotes or 'No matching extracted evidence is available yet.'}\n\n"
               "## Confirmed procedure\n[NEEDS REVIEW] Add verified steps and cite their sources. Do not guess commands.\n\n"
               "## Open questions\n[NEEDS REVIEW] Identify and resolve missing operational details before approval.\n")
    stamp = timestamp()
    with database() as conn:
        init(conn)
        cursor = conn.execute("INSERT INTO runbooks(project,process,environment,state,current_version,created_by,created_at,updated_at) VALUES(?,?,?,'draft',1,?,?,?)", (project, process, environment, user, stamp, stamp))
        runbook_id = cursor.lastrowid
        conn.execute("INSERT INTO runbook_versions VALUES(?,?,?,?,?)", (runbook_id, 1, content, user, stamp))
        for source_id, version in {(c["source_id"], c["version"]) for c in evidence}:
            conn.execute("INSERT INTO runbook_source_snapshots VALUES(?,?,?)", (runbook_id, source_id, version))
        event(conn, runbook_id, 1, "created", user)
        return dict(get_runbook(conn, project, runbook_id))


@router.get("/{runbook_id}")
def read_runbook(project: str, runbook_id: int, authorization: str | None = Header(None)):
    authorize(project, authorization)
    with database() as conn:
        init(conn)
        result = dict(get_runbook(conn, project, runbook_id))
        result["versions"] = [dict(r) for r in conn.execute("SELECT version,content,author,created_at FROM runbook_versions WHERE runbook_id=? ORDER BY version DESC", (runbook_id,))]
        result["history"] = [dict(r) for r in conn.execute("SELECT version,action,actor,comment,created_at FROM runbook_events WHERE runbook_id=? ORDER BY id DESC", (runbook_id,))]
        result["sources"] = [dict(r) for r in conn.execute("""SELECT rs.source_id,rs.version,s.filename,
          CASE WHEN s.id IS NULL OR s.deleted_at IS NOT NULL THEN 'removed'
               WHEN s.pending_version IS NOT NULL THEN 'pending_replacement'
               WHEN s.active_version!=rs.version THEN 'replaced' ELSE 'active' END AS status,
          (SELECT c.id FROM chunks c WHERE c.source_id=rs.source_id AND c.version=rs.version ORDER BY c.position LIMIT 1) AS first_chunk_id
          FROM runbook_source_snapshots rs LEFT JOIN sources s ON s.id=rs.source_id AND s.project=?
          WHERE rs.runbook_id=? ORDER BY s.filename,rs.version""", (project, runbook_id))]
        return result


@router.post("/{runbook_id}/sources")
def attach_source(project: str, runbook_id: int, body: AttachSource, authorization: str | None = Header(None)):
    user = authorize(project, authorization)
    with database() as conn:
        init(conn)
        conn.execute("BEGIN IMMEDIATE")
        runbook = get_runbook(conn, project, runbook_id)
        if runbook["state"] not in {"draft", "rejected"} or runbook["current_version"] != body.expected_version:
            raise HTTPException(409, "Draft changed or is not editable; refresh")
        source = conn.execute("SELECT id,active_version,pending_version FROM sources WHERE id=? AND project=? AND deleted_at IS NULL", (body.source_id, project)).fetchone()
        if not source:
            raise HTTPException(404, "Active source not found")
        if source["pending_version"] is not None:
            raise HTTPException(409, "This source has a replacement waiting for indexing; process it first")
        stale = conn.execute("SELECT 1 FROM runbook_source_snapshots WHERE runbook_id=? AND source_id=? AND version!=?", (runbook_id, body.source_id, source["active_version"])).fetchone()
        if stale:
            raise HTTPException(409, "This draft already references an older source version; create a new draft for review")
        saved = conn.execute("INSERT OR IGNORE INTO runbook_source_snapshots VALUES(?,?,?)", (runbook_id, body.source_id, source["active_version"]))
        if saved.rowcount:
            event(conn, runbook_id, runbook["current_version"], "source_attached", user, f"source {body.source_id}, version {source['active_version']}")
        return {"status": "attached" if saved.rowcount else "already_attached", "source_id": body.source_id, "version": source["active_version"]}


@router.put("/{runbook_id}")
def edit_runbook(project: str, runbook_id: int, body: EditDraft, authorization: str | None = Header(None)):
    user = authorize(project, authorization)
    if not body.content.strip():
        raise HTTPException(422, "Content cannot be blank")
    with database() as conn:
        init(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = get_runbook(conn, project, runbook_id)
        if row["state"] not in {"draft", "rejected"} or row["current_version"] != body.expected_version:
            raise HTTPException(409, "Draft changed or is not editable; refresh")
        version, stamp = row["current_version"] + 1, timestamp()
        conn.execute("INSERT INTO runbook_versions VALUES(?,?,?,?,?)", (runbook_id, version, body.content, user, stamp))
        conn.execute("UPDATE runbooks SET current_version=?,state='draft',updated_at=? WHERE id=?", (version, stamp, runbook_id))
        event(conn, runbook_id, version, "edited", user)
        return dict(get_runbook(conn, project, runbook_id))


@router.post("/{runbook_id}/{action}")
def transition(project: str, runbook_id: int, action: str, body: ReviewAction, authorization: str | None = Header(None)):
    user = authorize(project, authorization)
    if action not in {"submit", "approve", "reject"}:
        raise HTTPException(404, "Unknown review action")
    if action in {"approve", "reject"} and project_roles(user).get(project) != "reviewer":
        raise HTTPException(403, "Reviewer permission required")
    if action == "reject" and not body.comment.strip():
        raise HTTPException(422, "A rejection reason is required")
    with database() as conn:
        init(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = get_runbook(conn, project, runbook_id)
        expected_state = "draft" if action == "submit" else "submitted"
        if row["state"] != expected_state or row["current_version"] != body.expected_version:
            raise HTTPException(409, "Draft changed or action is not available; refresh")
        if action == "approve" and "[NEEDS REVIEW]" in row["content"]:
            raise HTTPException(422, "Resolve the NEEDS REVIEW placeholders before approval")
        if action == "approve":
            stale = conn.execute("""SELECT 1 FROM runbook_source_snapshots rs
              LEFT JOIN sources s ON s.id=rs.source_id AND s.project=?
              WHERE rs.runbook_id=? AND (s.id IS NULL OR s.deleted_at IS NOT NULL
                OR s.active_version!=rs.version OR s.pending_version IS NOT NULL) LIMIT 1""",
              (project, runbook_id)).fetchone()
            if stale:
                raise HTTPException(409, "A source used by this draft changed or is awaiting indexing. Process the latest source and create a new draft for review.")
        new_state = {"submit": "submitted", "approve": "approved", "reject": "rejected"}[action]
        conn.execute("UPDATE runbooks SET state=?,updated_at=? WHERE id=?", (new_state, timestamp(), runbook_id))
        event(conn, runbook_id, row["current_version"], action, user, body.comment.strip())
        return dict(get_runbook(conn, project, runbook_id))
