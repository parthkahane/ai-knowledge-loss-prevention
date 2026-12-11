"""Serve fictional dashboard data in an isolated /tmp database for browser QA.

Processing services are mocked; this helper does not test model or graph accuracy.
"""
import os
from pathlib import Path
from unittest.mock import patch

import uvicorn
from backend import documentation, graph, knowledge, retrieval, sources
from backend.main import app

path = Path(os.environ["EDI_SQLITE_PATH"]).resolve()
if path.parent.parent != Path('/tmp') or not path.parent.name.startswith('edi-overview-ui.'):
    raise RuntimeError("Overview preview requires an isolated /tmp/edi-overview-ui.* directory")

sources.sessions['overview-preview-fixture'] = 'reviewer'
auth = 'Bearer overview-preview-fixture'
examples = [
    ('recovery.txt', 'Asha performed the production restore. Bao observed the production restore.', [
        {'person':'Asha','process':'restore','environment':'production','role':'performed','quote':'Asha performed the production restore.'},
        {'person':'Bao','process':'restore','environment':'production','role':'observed','quote':'Bao observed the production restore.'},
    ]),
    ('deployment.txt', 'Dev and Sana independently performed the routine deployment.', [
        {'person':'Dev','process':'routine deployment','environment':'unspecified','role':'performed','quote':'Dev and Sana independently performed the routine deployment.'},
        {'person':'Sana','process':'routine deployment','environment':'unspecified','role':'performed','quote':'Dev and Sana independently performed the routine deployment.'},
    ]),
]
for filename, text, candidates in examples:
    result = sources.ingest('Atlas', 'overview-preview:' + filename, filename, text.encode())
    with patch.object(knowledge, 'model_extract', return_value=candidates):
        knowledge.extract('Atlas', result['source_id'], auth)
for process, environment in [('restore','production'), ('restore','staging'), ('routine deployment','unspecified')]:
    knowledge.mark_critical('Atlas', knowledge.Critical(process=process, environment=environment), auth)
draft = documentation.create_draft('Atlas', documentation.NewDraft(process='routine deployment', environment='unspecified'), auth)
documentation.edit_runbook('Atlas', draft['id'], documentation.EditDraft(content='Fictional reviewed deployment guide.', expected_version=1), auth)
review = documentation.ReviewAction(expected_version=2)
documentation.transition('Atlas', draft['id'], 'submit', review, auth)
documentation.transition('Atlas', draft['id'], 'approve', review, auth)

retrieval.index_project = lambda project: {'indexed': len(retrieval.active_chunks(project))}
knowledge.model_extract = lambda text: []
graph.synchronize = lambda project, evidence: len(evidence)
uvicorn.run(app, host='127.0.0.1', port=18765, log_level='warning')
