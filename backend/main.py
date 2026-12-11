from fastapi import FastAPI, Header
from backend.sources import router
from backend.knowledge import router as knowledge_router
from backend.retrieval import router as retrieval_router
from backend.assistant import router as assistant_router
from backend.documentation import router as documentation_router
from backend.graph import router as graph_router
from backend.instance import database_id, workspace_id
from backend.sources import authorize
from backend.processing import router as processing_router
from backend.processing import recover_queued
from backend.context_mentions import router as context_router
from backend.directory import router as directory_router

app = FastAPI(title="AI Knowledge Loss Prevention System")
app.include_router(router)
app.include_router(knowledge_router)
app.include_router(retrieval_router)
app.include_router(assistant_router)
app.include_router(documentation_router)
app.include_router(graph_router)
app.include_router(processing_router)
app.include_router(context_router)
app.include_router(directory_router)


@app.on_event("startup")
def resume_upload_processing():
    recover_queued()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/health")
def api_health() -> dict[str, str]:
    """Identify the API through the frontend proxy without exposing credentials."""
    return {"status": "ok", "service": "knowledge-lens-api", "workspace": workspace_id()}


@app.get("/api/projects/{project}/watcher-identity")
def watcher_identity(project: str, authorization: str | None = Header(None)) -> dict[str, str]:
    """Let an authorized local watcher verify it is using the same database."""
    authorize(project, authorization)
    return {"workspace": workspace_id(), "database": database_id()}
