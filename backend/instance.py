"""Identify the project checkout without exposing its filesystem path."""
import hashlib
import os
from pathlib import Path


def workspace_id():
    root = Path(__file__).resolve().parent.parent
    return hashlib.sha256(os.fsencode(str(root))).hexdigest()


def database_id():
    """Identify the configured SQLite file without returning its path."""
    path = Path(os.environ.get("EDI_SQLITE_PATH", "data/knowledge.sqlite3")).resolve()
    return hashlib.sha256(os.fsencode(str(path))).hexdigest()
