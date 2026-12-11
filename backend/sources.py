"""Local demo sessions and versioned evidence storage."""
import hashlib
import io
import logging
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from pathlib import Path

from fastapi import APIRouter, File, Header, HTTPException, UploadFile
from pydantic import BaseModel

router = APIRouter(prefix="/api")
sessions = {}
users = {"reviewer": {"Atlas": "reviewer", "Borealis": "reviewer"},
         "atlas": {"Atlas": "member"}, "borealis": {"Borealis": "member"}}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def database():
    path = Path(os.environ.get("EDI_SQLITE_PATH", "data/knowledge.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS sources (
      id INTEGER PRIMARY KEY, project TEXT NOT NULL, source_identity TEXT NOT NULL,
      filename TEXT NOT NULL, source_type TEXT NOT NULL, active_version INTEGER,
      status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
      deleted_at TEXT, pending_version INTEGER, UNIQUE(project, source_identity));
    CREATE TABLE IF NOT EXISTS versions (
      source_id INTEGER NOT NULL REFERENCES sources(id), version INTEGER NOT NULL,
      content_hash TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL,
      PRIMARY KEY(source_id, version));
    CREATE TABLE IF NOT EXISTS chunks (
      id TEXT PRIMARY KEY, source_id INTEGER NOT NULL, version INTEGER NOT NULL,
      position INTEGER NOT NULL, text TEXT NOT NULL,
      FOREIGN KEY(source_id, version) REFERENCES versions(source_id, version));
    CREATE TABLE IF NOT EXISTS managed_projects (
      name TEXT PRIMARY KEY COLLATE NOCASE, description TEXT NOT NULL DEFAULT '',
      created_by TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS employees (
      username TEXT PRIMARY KEY COLLATE NOCASE, full_name TEXT NOT NULL,
      job_title TEXT NOT NULL DEFAULT '', department TEXT NOT NULL DEFAULT '',
      password_hash TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS project_memberships (
      project TEXT NOT NULL, username TEXT NOT NULL COLLATE NOCASE,
      role TEXT NOT NULL CHECK(role IN ('member','reviewer')),
      created_at TEXT NOT NULL, PRIMARY KEY(project,username),
      FOREIGN KEY(username) REFERENCES employees(username));
    """)
    if "pending_version" not in {row["name"] for row in conn.execute("PRAGMA table_info(sources)")}:
        try:
            conn.execute("ALTER TABLE sources ADD COLUMN pending_version INTEGER")
        except sqlite3.OperationalError:
            if "pending_version" not in {row["name"] for row in conn.execute("PRAGMA table_info(sources)")}:
                raise
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def authorize(project, authorization):
    token = (authorization or "").removeprefix("Bearer ")
    user = sessions.get(token)
    if not user:
        raise HTTPException(401, "Sign in first")
    if project not in project_roles(user):
        raise HTTPException(403, "No access to this project")
    return user


def project_roles(username):
    """Read memberships on every request so changes take effect immediately."""
    roles = dict(users.get(username, {}))
    with database() as conn:
        if username == "reviewer":
            roles.update({row["name"]: "reviewer" for row in conn.execute("SELECT name FROM managed_projects")})
        else:
            roles.update({row["project"]: row["role"] for row in conn.execute(
                "SELECT project,role FROM project_memberships WHERE username=?", (username,))})
    return roles


def current_user(authorization):
    user = sessions.get((authorization or "").removeprefix("Bearer "))
    if not user:
        raise HTTPException(401, "Sign in first")
    return user


class Login(BaseModel):
    username: str
    password: str


def docx_text(document):
    """Read paragraphs and table cells in document order, including nested tables."""
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    def walk(parent, element):
        for child in element.iterchildren():
            if isinstance(child, CT_P):
                text = Paragraph(child, parent).text.strip()
                if text:
                    yield text
            elif isinstance(child, CT_Tbl):
                table = Table(child, parent)
                for row in table.rows:
                    seen = set()
                    for cell in row.cells:
                        # A merged cell can appear repeatedly in the same row.
                        if cell._tc in seen:
                            continue
                        seen.add(cell._tc)
                        yield from walk(cell, cell._tc)

    return "\n".join(walk(document, document.element.body))


@router.post("/login")
def login(credentials: Login):
    password = os.environ.get("EDI_DEMO_PASSWORD")
    if not password:
        raise HTTPException(503, "Set EDI_DEMO_PASSWORD to enable demo sign-in")
    username = credentials.username.strip().lower()
    if username in users:
        valid = secrets.compare_digest(credentials.password, password)
    else:
        from backend.directory import verify_password
        with database() as conn:
            row = conn.execute("SELECT username,full_name,password_hash FROM employees WHERE username=?", (username,)).fetchone()
        valid = bool(row and verify_password(credentials.password, row["password_hash"]))
    if not valid:
        raise HTTPException(401, "Invalid credentials")
    token = secrets.token_urlsafe(32)
    sessions[token] = username
    name = username if username in users else row["full_name"]
    return {"token": token, "projects": project_roles(username), "is_admin": username == "reviewer", "full_name": name}


def parse_file(filename, data):
    suffix = Path(filename).suffix.lower()
    try:
        if suffix in {".txt", ".md"}:
            text = data.decode("utf-8-sig")
        elif suffix == ".eml":
            message = BytesParser(policy=policy.default).parsebytes(data)
            body = message.get_body(preferencelist=("plain",)) if message.is_multipart() else message
            text = "\n".join([f"Subject: {message.get('subject', '')}", f"From: {message.get('from', '')}", str(body.get_content()) if body else ""])
        elif suffix == ".pdf":
            from pypdf import PdfReader
            text = "\n\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
            if not text.strip():
                raise ValueError("No selectable text found; scanned PDFs require OCR")
        elif suffix == ".docx":
            from docx import Document
            text = docx_text(Document(io.BytesIO(data)))
        else:
            raise ValueError("Supported formats: .txt, .md, .pdf, .docx, .eml")
        if not text.strip():
            raise ValueError("Document contains no readable text")
        return text.strip()
    except Exception as exc:
        raise ValueError(f"Could not read {filename}: {exc}") from exc


def ingest(project, identity, filename, data, auto_requested_by=None):
    text = parse_file(filename, data)
    digest = hashlib.sha256(data).hexdigest()
    stamp = timestamp()
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM sources WHERE project=? AND source_identity=?", (project, identity)).fetchone()
        if row and row["active_version"]:
            old = conn.execute("SELECT content_hash FROM versions WHERE source_id=? AND version=?", (row["id"], row["active_version"])).fetchone()
            if old[0] == digest and not row["deleted_at"]:
                cancelled = row["pending_version"] is not None
                if row["pending_version"] is not None:
                    conn.execute("UPDATE sources SET pending_version=NULL,status='stored',updated_at=? WHERE id=?", (stamp, row["id"]))
                    if auto_requested_by:
                        from backend.processing_queue import request
                        request(conn, project, auto_requested_by)
                return {"status": "unchanged", "source_id": row["id"], "version": row["active_version"], "chunks": 0, "pending_cancelled": cancelled}
            if row["pending_version"] is not None and not row["deleted_at"]:
                pending = conn.execute("SELECT content_hash FROM versions WHERE source_id=? AND version=?", (row["id"], row["pending_version"])).fetchone()
                if pending and pending[0] == digest:
                    if auto_requested_by:
                        from backend.processing_queue import request
                        request(conn, project, auto_requested_by)
                    return {"status": "unchanged", "source_id": row["id"], "version": row["pending_version"], "chunks": 0, "pending": True}
        if row:
            source_id = row["id"]
            version = (conn.execute("SELECT MAX(version) FROM versions WHERE source_id=?", (source_id,)).fetchone()[0] or 0) + 1
        else:
            source_id = conn.execute("INSERT INTO sources(project,source_identity,filename,source_type,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?)", (project, identity, filename, Path(filename).suffix.lower(), "processing", stamp, stamp)).lastrowid
            version = 1
        conn.execute("INSERT INTO versions VALUES(?,?,?,?,?)", (source_id, version, digest, text, stamp))
        pieces = []
        start = 0
        while start < len(text):
            end = min(start + 1200, len(text))
            if end < len(text) and text[end - 1].isalnum() and text[end].isalnum():
                boundary = text.rfind(" ", start, end)
                if boundary > start:
                    end = boundary + 1
                else:
                    while end < len(text) and text[end - 1].isalnum() and text[end].isalnum():
                        end += 1
            pieces.append(text[start:end])
            start = end
        for position, piece in enumerate(pieces):
            conn.execute("INSERT INTO chunks VALUES(?,?,?,?,?)", (f"{source_id}:{version}:{position}", source_id, version, position, piece))
        pending = bool(row and row["active_version"] and not row["deleted_at"])
        if pending:
            conn.execute("UPDATE sources SET pending_version=?,status='pending_index',updated_at=? WHERE id=?", (version, stamp, source_id))
        else:
            conn.execute("UPDATE sources SET filename=?,source_type=?,active_version=?,pending_version=NULL,status='stored',updated_at=?,deleted_at=NULL WHERE id=?", (filename, Path(filename).suffix.lower(), version, stamp, source_id))
        if auto_requested_by:
            from backend.processing_queue import request
            request(conn, project, auto_requested_by)
    return {"status": "updated" if row else "created", "source_id": source_id, "version": version, "chunks": len(pieces), "pending": pending}


@router.post("/projects/{project}/sources")
async def upload(project: str, file: UploadFile = File(...), authorization: str | None = Header(None)):
    user = authorize(project, authorization)
    filename = Path(file.filename or "").name
    if not filename or filename in {".", ".."}:
        raise HTTPException(400, "A filename is required")
    data = await file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(413, "Maximum upload size is 20 MiB")
    try:
        auto = os.environ.get("EDI_AUTO_PROCESS_UPLOADS", "1") != "0"
        result = ingest(project, f"upload:{filename}", filename, data, auto_requested_by=user if auto else None)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if auto:
        from backend import processing
        try:
            processing.start_queued(project)
        except Exception:
            logging.getLogger(__name__).exception("Could not schedule upload processing for project %s", project)
            result["processing"] = "needs_attention"
        else:
            result["processing"] = "queued" if result["status"] != "unchanged" or result.get("pending") or result.get("pending_cancelled") else "unchanged"
    else:
        result["processing"] = "manual"
    return result


@router.get("/projects/{project}/sources")
def list_sources(project: str, authorization: str | None = Header(None)):
    authorize(project, authorization)
    with database() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM sources WHERE project=? AND deleted_at IS NULL ORDER BY filename", (project,))]


@router.delete("/projects/{project}/sources/{source_id}")
def delete_source(project: str, source_id: int, authorization: str | None = Header(None)):
    user = authorize(project, authorization)
    auto = os.environ.get("EDI_AUTO_GRAPH_SYNC", "1") != "0"
    with database() as conn:
        result = conn.execute("UPDATE sources SET deleted_at=?,status='deleted',updated_at=? WHERE project=? AND id=? AND deleted_at IS NULL", (timestamp(), timestamp(), project, source_id))
        if not result.rowcount:
            raise HTTPException(404, "Source not found")
        if auto:
            from backend.processing_queue import request
            request(conn, project, user, kind="graph")
    if auto:
        from backend.processing_queue import dispatch
        return {"status": "deleted", "graph_update": dispatch(project)}
    return {"status": "deleted", "graph_update": "manual"}


@router.get("/projects/{project}/chunks/{chunk_id}")
def get_chunk(project: str, chunk_id: str, authorization: str | None = Header(None)):
    authorize(project, authorization)
    with database() as conn:
        row = conn.execute("SELECT c.*, s.filename, s.project FROM chunks c JOIN sources s ON s.id=c.source_id AND s.active_version=c.version WHERE c.id=? AND s.project=? AND s.deleted_at IS NULL", (chunk_id, project)).fetchone()
        if not row:
            raise HTTPException(404, "Active passage not found")
        return dict(row)
