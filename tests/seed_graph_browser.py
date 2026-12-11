"""Populate only an explicitly supplied temporary SQLite database for browser QA."""
import os
from pathlib import Path
from unittest.mock import patch

from backend import knowledge, sources

path = Path(os.environ["EDI_SQLITE_PATH"]).resolve()
if not str(path).startswith("/tmp/edi-graph-ui."):
    raise RuntimeError("Browser QA seed requires an isolated /tmp/edi-graph-ui.* database")
sources.sessions["browser-test"] = "atlas"
for filename, text, role in [("meeting.txt", "Mira performed the production restore.", "performed"), ("observation.txt", "Dev observed the production restore.", "observed")]:
    doc = sources.ingest("Atlas", filename, filename, text.encode())
    person = "Mira" if role == "performed" else "Dev"
    candidate = {"person": person, "process": "restore", "environment": "production", "role": role, "quote": text}
    with patch.object(knowledge, "model_extract", return_value=[candidate]):
        knowledge.extract("Atlas", doc["source_id"], "Bearer browser-test")
