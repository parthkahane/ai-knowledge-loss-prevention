"""Index passages without network dependencies for behavior-focused tests."""
from unittest.mock import patch
from backend import retrieval


def index_for_test(project="Atlas"):
    with patch.object(retrieval, "embed", side_effect=lambda texts: [[0.1, 0.2] for _ in texts]), \
         patch.object(retrieval, "ensure_collection"), patch.object(retrieval, "qdrant"):
        return retrieval.index_project(project)
