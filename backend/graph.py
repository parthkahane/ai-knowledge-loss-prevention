"""Neo4j projection of active, project-scoped evidence claims."""
import base64
import hashlib
import json
import os
import threading
import urllib.parse
import urllib.request

from fastapi import APIRouter, Header, HTTPException

from backend.knowledge import claims, clean
from backend.sources import authorize
from backend import context_mentions

router = APIRouter(prefix="/api/projects/{project}/graph")
_sync_lock = threading.Lock()


def claim_key(claim):
    # The digest prevents a reused SQLite numeric ID from reviving unrelated evidence.
    fields = [claim[key] for key in ("project", "source_id", "version", "chunk_id", "person", "process", "environment", "role", "quote")]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def execute(statements):
    base = os.getenv("EDI_NEO4J_URL", "http://127.0.0.1:7474").rstrip("/")
    username = os.getenv("EDI_NEO4J_USER", "neo4j")
    password = os.getenv("EDI_NEO4J_PASSWORD")
    no_auth = os.getenv("EDI_NEO4J_AUTH_DISABLED") == "1"
    if no_auth and urllib.parse.urlparse(base).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("Unauthenticated Neo4j is permitted only on localhost")
    if not password and not no_auth:
        raise RuntimeError("Set EDI_NEO4J_PASSWORD and start Neo4j")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if not no_auth:
        token = base64.b64encode(f"{username}:{password}".encode()).decode()
        headers["Authorization"] = f"Basic {token}"
    payload = json.dumps({"statements": statements}).encode()
    request = urllib.request.Request(base + "/db/neo4j/tx/commit", data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
        if result.get("errors"):
            raise RuntimeError("Neo4j rejected the graph transaction")
        return result["results"]
    except (OSError, ValueError, KeyError) as exc:
        raise RuntimeError("Neo4j unavailable or authentication failed; check its status and configuration") from exc


def synchronize(project, evidence):
    namespace = os.getenv("EDI_GRAPH_NAMESPACE", "edi_local")
    items = [{"key": claim_key(c), "person": c["person"], "person_key": clean(c["person"]).casefold(),
              "process": c["process"], "process_key": clean(c["process"]).casefold(),
              "environment": c["environment"], "environment_key": clean(c["environment"]).casefold(),
              "role": c["role"], "quote": c["quote"], "chunk_id": c["chunk_id"],
              "filename": c["filename"], "version": c["version"]} for c in evidence]
    mentions = context_mentions.active(project)
    contexts = [{"key": context_mentions.mention_key(m), "category": m["category"], "name": m["name"],
                 "name_key": clean(m["name"]).casefold(), "quote": m["quote"], "chunk_id": m["chunk_id"],
                 "source_id": m["source_id"], "filename": m["filename"], "version": m["version"]} for m in mentions]
    # No graph records are deleted; retired evidence is kept for audit and marked inactive.
    execute([
        {"statement": """UNWIND $items AS item
          MERGE (e:KLP_Evidence {namespace:$namespace,project:$project,key:item.key})
          SET e.active=true,e.role=item.role,e.quote=item.quote,e.chunk_id=item.chunk_id,
              e.filename=item.filename,e.version=item.version
          MERGE (p:KLP_Person {namespace:$namespace,project:$project,key:item.person_key})
          SET p.name=item.person
          MERGE (x:KLP_Process {namespace:$namespace,project:$project,key:item.process_key,environment_key:item.environment_key})
          SET x.name=item.process,x.environment=item.environment
          MERGE (p)-[:KLP_HAS_EVIDENCE]->(e)
          MERGE (e)-[:KLP_ABOUT_PROCESS]->(x)""",
         "parameters": {"namespace": namespace, "project": project, "items": items}},
        {"statement": """MATCH (e:KLP_Evidence {namespace:$namespace,project:$project})
          WHERE NOT e.key IN $active_keys SET e.active=false""",
         "parameters": {"namespace": namespace, "project": project, "active_keys": [item["key"] for item in items]}},
        {"statement": """UNWIND $items AS item
          MERGE (p:KLP_Project {namespace:$namespace,project:$project})
          MERGE (d:KLP_Document {namespace:$namespace,project:$project,source_id:item.source_id,version:item.version})
          SET d.filename=item.filename
          MERGE (e:KLP_ContextEvidence {namespace:$namespace,project:$project,key:item.key})
          SET e.active=true,e.quote=item.quote,e.chunk_id=item.chunk_id,e.filename=item.filename,e.version=item.version
          MERGE (x:KLP_Context {namespace:$namespace,project:$project,category:item.category,key:item.name_key})
          SET x.name=item.name
          MERGE (p)-[:KLP_HAS_DOCUMENT]->(d)
          MERGE (d)-[:KLP_HAS_CONTEXT_EVIDENCE]->(e)
          MERGE (e)-[:KLP_MENTIONS]->(x)""",
         "parameters": {"namespace": namespace, "project": project, "items": contexts}},
        {"statement": """MATCH (e:KLP_ContextEvidence {namespace:$namespace,project:$project})
          WHERE NOT e.key IN $active_keys SET e.active=false""",
         "parameters": {"namespace": namespace, "project": project, "active_keys": [item["key"] for item in contexts]}}
    ])
    return len(items)


def read_keys(project):
    results = execute([{"statement": """MATCH (p:KLP_Person)-[:KLP_HAS_EVIDENCE]->(e:KLP_Evidence)-[:KLP_ABOUT_PROCESS]->(x:KLP_Process)
      WHERE e.namespace=$namespace AND e.project=$project AND e.active=true
      AND p.namespace=$namespace AND p.project=$project AND x.namespace=$namespace AND x.project=$project
      RETURN DISTINCT e.key AS key""", "parameters": {"namespace": os.getenv("EDI_GRAPH_NAMESPACE", "edi_local"), "project": project}}])
    return {row["row"][0] for row in results[0]["data"]}


def read_context_keys(project):
    results = execute([{"statement": """MATCH (d:KLP_Document)-[:KLP_HAS_CONTEXT_EVIDENCE]->(e:KLP_ContextEvidence)-[:KLP_MENTIONS]->(x:KLP_Context)
      WHERE e.namespace=$namespace AND e.project=$project AND e.active=true
      AND d.namespace=$namespace AND d.project=$project AND x.namespace=$namespace AND x.project=$project
      RETURN DISTINCT e.key AS key""", "parameters": {"namespace": os.getenv("EDI_GRAPH_NAMESPACE", "edi_local"), "project": project}}])
    return {row["row"][0] for row in results[0]["data"]}


def sync_project(project, authorization):
    """Serialize writes and take the evidence snapshot after acquiring the lock."""
    with _sync_lock:
        evidence = claims(project, authorization)
        before = {claim_key(c) for c in evidence}
        context_before = {context_mentions.mention_key(m) for m in context_mentions.active(project)}
        count = synchronize(project, evidence)
        after = {claim_key(c) for c in claims(project, authorization)}
        context_after = {context_mentions.mention_key(m) for m in context_mentions.active(project)}
        return count, before != after or context_before != context_after


@router.post("/sync")
def sync_graph(project: str, authorization: str | None = Header(None)):
    authorize(project, authorization)
    try:
        count, changed = sync_project(project, authorization)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"status": "synchronized", "claims": count, "changed_during_sync": changed}


@router.get("")
def graph_view(project: str, authorization: str | None = Header(None)):
    authorize(project, authorization)
    current = claims(project, authorization)
    contexts = context_mentions.active(project)
    try:
        keys = read_keys(project)
        context_keys = read_context_keys(project) if contexts else set()
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    # SQLite is authoritative for access and active source versions, including during sync races.
    active = [c for c in current if claim_key(c) in keys]
    active_context = [m for m in contexts if context_mentions.mention_key(m) in context_keys]
    return {"claims": active, "pending_count": len(current) - len(active),
            "context_mentions": active_context, "context_pending_count": len(contexts) - len(active_context)}
