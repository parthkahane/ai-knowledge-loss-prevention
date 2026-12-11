"""Project-scoped vector retrieval via Ollama embeddings and Qdrant HTTP."""
import json
import hashlib
import os
import urllib.error
import urllib.request
import uuid

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from backend.sources import authorize, database, timestamp

router = APIRouter(prefix="/api/projects/{project}")
COLLECTION = os.getenv("EDI_QDRANT_COLLECTION", "edi_evidence_v1")


def request_json(url, method="GET", body=None, timeout=60):
    payload = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=payload, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Service request failed: {exc}") from exc


def embed(texts, purpose="document"):
    url = os.getenv("EDI_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    model = os.getenv("EDI_EMBED_MODEL", "nomic-embed-text")
    if model.split(":")[0] == "nomic-embed-text":
        prefix = "search_query: " if purpose == "query" else "search_document: "
        texts = [prefix + text for text in texts]
    result = request_json(url + "/api/embed", "POST", {"model": model, "input": texts}, timeout=180)
    vectors = result.get("embeddings")
    if not isinstance(vectors, list) or len(vectors) != len(texts) or not all(isinstance(v, list) and v for v in vectors):
        raise RuntimeError("Embedding model returned invalid vectors")
    if len({len(v) for v in vectors}) != 1:
        raise RuntimeError("Embedding model returned inconsistent vector dimensions")
    return vectors


def qdrant(path, method="GET", body=None):
    return request_json(os.getenv("EDI_QDRANT_URL", "http://127.0.0.1:6333").rstrip("/") + path, method, body)


def ensure_collection(size):
    names = [item["name"] for item in qdrant("/collections")["result"]["collections"]]
    if COLLECTION not in names:
        qdrant(f"/collections/{COLLECTION}", "PUT", {"vectors": {"size": size, "distance": "Cosine"}})
    details = qdrant(f"/collections/{COLLECTION}")["result"]["config"]["params"]["vectors"]
    if not isinstance(details, dict) or details.get("size") != size or details.get("distance", "").lower() != "cosine":
        raise RuntimeError("Qdrant collection dimensions or distance differ from the configured embedding model; use a new EDI_QDRANT_COLLECTION")


def active_chunks(project):
    with database() as conn:
        return [dict(row) for row in conn.execute("""SELECT c.id AS chunk_id,c.text,c.version,c.source_id,s.filename
          FROM chunks c JOIN sources s ON s.id=c.source_id AND s.active_version=c.version
          WHERE s.project=? AND s.deleted_at IS NULL ORDER BY s.id,c.position""", (project,))]


def index_project(project):
    # Index both the current and staged versions before changing visibility.
    with database() as conn:
        pending = [(row["id"], row["pending_version"]) for row in conn.execute(
            "SELECT id,pending_version FROM sources WHERE project=? AND deleted_at IS NULL AND pending_version IS NOT NULL", (project,))]
        chunks = [dict(row) for row in conn.execute("""SELECT c.id AS chunk_id,c.text,c.version,c.source_id,s.filename
          FROM chunks c JOIN sources s ON s.id=c.source_id
          WHERE s.project=? AND s.deleted_at IS NULL AND (c.version=s.active_version OR c.version=s.pending_version)
          ORDER BY s.id,c.version,c.position""", (project,))]
    if not chunks:
        return {"indexed": 0}
    count = 0
    for offset in range(0, len(chunks), 16):
        batch = chunks[offset:offset + 16]
        vectors = embed([item["text"] for item in batch])
        ensure_collection(len(vectors[0]))
        points = [{"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{project}:{item['chunk_id']}")),
                   "vector": vector, "payload": {"project": project, "chunk_id": item["chunk_id"],
                                                   "text_hash": hashlib.sha256(item["text"].encode()).hexdigest()}}
                  for item, vector in zip(batch, vectors)]
        qdrant(f"/collections/{COLLECTION}/points?wait=true", "PUT", {"points": points})
        count += len(points)
    activated = 0
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for source_id, version in pending:
            cursor = conn.execute("""UPDATE sources SET active_version=?,pending_version=NULL,status='stored',updated_at=?
              WHERE id=? AND project=? AND deleted_at IS NULL AND pending_version=?""",
              (version, timestamp(), source_id, project, version))
            activated += cursor.rowcount
    return {"indexed": count, "activated": activated}


def search(project, query, limit=5):
    vector = embed([query], "query")[0]
    ensure_collection(len(vector))
    result = qdrant(f"/collections/{COLLECTION}/points/query", "POST", {
        "query": vector, "filter": {"must": [{"key": "project", "match": {"value": project}}]},
        "limit": 100, "with_payload": True})
    hits = result["result"]["points"]
    active = {row["chunk_id"]: row for row in active_chunks(project)}
    output = []
    for hit in hits:
        payload = hit.get("payload") or {}
        item = active.get(payload.get("chunk_id")) if payload.get("project") == project else None
        if item and payload.get("text_hash") == hashlib.sha256(item["text"].encode()).hexdigest():
            output.append({**item, "score": hit["score"]})
            if len(output) >= limit:
                break
    return output


class SearchQuery(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=5, ge=1, le=20)


@router.post("/index")
def index_endpoint(project: str, authorization: str | None = Header(None)):
    authorize(project, authorization)
    try:
        return index_project(project)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/search")
def search_endpoint(project: str, body: SearchQuery, authorization: str | None = Header(None)):
    authorize(project, authorization)
    try:
        return {"results": search(project, body.query, body.limit), "kind": "raw_retrieval"}
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
