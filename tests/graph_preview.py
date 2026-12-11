"""Serve fictional graph data in an isolated /tmp database for browser QA only.

Graph storage is mocked here; this helper does not test Neo4j connectivity.
"""
import os
from pathlib import Path
from unittest.mock import patch

import uvicorn
from backend import graph, knowledge, sources
from backend.main import app

path = Path(os.environ["EDI_SQLITE_PATH"]).resolve()
if path.parent.parent != Path('/tmp') or not path.parent.name.startswith('edi-graph-ui.'):
    raise RuntimeError("Graph preview requires an isolated /tmp/edi-graph-ui.* directory")

sources.sessions['graph-preview-fixture'] = 'reviewer'
auth = 'Bearer graph-preview-fixture'
examples = [
    ('meeting.txt', 'Mira performed the production restore. Dev observed the production restore.', [
        {'person':'Mira','process':'restore','environment':'production','role':'performed','quote':'Mira performed the production restore.'},
        {'person':'Dev','process':'restore','environment':'production','role':'observed','quote':'Dev observed the production restore.'},
    ]),
    ('practice.txt', 'Mira performed the staging restore.', [
        {'person':'Mira','process':'restore','environment':'staging','role':'performed','quote':'Mira performed the staging restore.'},
    ]),
]
for filename, text, candidates in examples:
    result = sources.ingest('Atlas', 'graph-preview:' + filename, filename, text.encode())
    with patch.object(knowledge, 'model_extract', return_value=candidates):
        knowledge.extract('Atlas', result['source_id'], auth)

graph.synchronize = lambda project, evidence: len(evidence)
graph.read_keys = lambda project: {graph.claim_key(c) for c in knowledge.claims(project, auth)}
uvicorn.run(app, host='127.0.0.1', port=18765, log_level='warning')
