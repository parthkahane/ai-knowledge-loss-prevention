# AI Knowledge Loss Prevention System using Large Language Models and Knowledge Graphs

**Knowledge Lens** is a VIT Pune EDI project for teams that need to preserve working knowledge when people change roles, take leave, or hand over a system. It helps a team answer three questions about a critical task. **Who has done it? Where is the evidence? Do we have an up-to-date, reviewed procedure?**

**Start here:** [Problem and proposed solution](#problem-statement) · [Industry examples](#day-to-day-industry-use) · [Module guide](#module-guide) · [Architecture and technology stack](#architecture-and-technology-stack) · [Installation](#set-up-on-wsl-ubuntu) · [Create projects and employees](#create-projects-and-employees) · [Exam demonstration](#prepare-an-isolated-atlas-exam-demo) · [Verification and limitations](#ff180-module-status).

## Problem statement

A release engineer is on leave when a deployment fails. The team finds an old deployment guide, an email about the last rollback, and a handover note from a rehearsal. A search for “rollback” finds all three. To decide what to do, someone still has to establish who performed the **production** rollback, whether the rehearsal was in **staging**, and which instructions a reviewer has checked. A name appearing frequently in documents is a poor substitute for those answers.

This is the knowledge-loss problem the project addresses. Useful experience is scattered across documents, some steps exist only in a colleague’s memory, and procedures become stale. A team needs to see both the knowledge it can recover and the gaps that still require a conversation, training session, or updated procedure.

## Proposed solution

Knowledge Lens builds a project workspace around the team’s own documents. It splits each document into passages, uses a local language model to identify statements about people and work, and preserves the quotation behind each statement. People can search the original passages, ask questions in everyday language, or explore relationships visually. A reviewer can correct the interpretation and turn documented knowledge into a versioned procedure called a **runbook**.

In the fictional Atlas example, Meera performed a production database rollback and Dev observed it. Later, Sana performed a rollback in staging. All three people are relevant to a handover, but the sources still identify only **one production practitioner**. Approving a production runbook addresses the missing documentation. Evidence that another person actually performed the production task would address the separate practitioner gap.

## Day-to-day industry use

| Work situation | What someone does in Knowledge Lens | What the team can decide |
| --- | --- | --- |
| A new engineer joins a project | The administrator assigns project access. The engineer opens **Ask**, asks what to check before rollback, and follows the citation to the release email. | Which check is documented and which question still needs an experienced colleague. |
| A specialist is about to take leave | A lead opens **Risks**, selects a critical process and environment, then checks the underlying claims in **Expertise**. | Whether to schedule a supervised handover and whose experience to verify. |
| An incident is in progress | An engineer opens **Search** for the original wording and **Documentation** for a reviewed runbook. | Which instructions have a current source and where to escalate a missing step. The tool does not execute recovery actions. |
| A procedure changes | A contributor uploads the replacement document. A reviewer checks the new claims and the status of runbooks linked to the old version. | Which procedures need review before the team relies on them again. |
| A lead prepares a weekly continuity review | **Overview** highlights coverage and documentation gaps. The lead opens the specific finding and its evidence. | Whether the next action is training a backup practitioner, reviewing a claim, or documenting a process. |

## Module guide

The modules below follow one piece of knowledge from account setup to an approved procedure. **Member** and **Reviewer** describe application permissions. Words such as **performed** and **observed** describe a person’s role in a source document.

| Module | Input and user action | How it works and what comes out |
| --- | --- | --- |
| **1. Manage — projects, people and access** | The local administrator creates a project, adds an employee profile with a username and password, and assigns a project role. | The backend checks membership on project requests. Members work in assigned projects. Project reviewers can also review evidence, mark critical work, and approve runbooks. The built-in administrator manages the directory. An account assignment grants access. Evidence of expertise comes separately from sources. [Directory API](backend/directory.py) · [Manage screen](frontend/src/Directory.tsx) |
| **2. Sources — collection and versioning** | Upload a text file, Markdown, text-based PDF, DOCX, or exported EML. A folder importer is available for repeated imports. | The backend reads the text, divides it into passages and records the project, source and version in SQLite. When a replacement arrives, the previous active version remains available until replacement indexing succeeds. This preserves usable evidence during processing. [Source handling](backend/sources.py) · [Folder importer](backend/import_folder.py) |
| **3. Processing — background work** | An upload queues work. From **Sources**, a user can also select **Process all sources** and inspect progress. | The processing job coordinates passage indexing, evidence extraction and graph synchronization. A stored file can therefore appear in Sources before semantic search or the graph is ready. A watched folder can opt into this pipeline with `--process`. [Processing jobs](backend/processing.py) · [Processing panel](frontend/src/ProcessingPanel.tsx) |
| **4. Extraction and evidence review** | The model reads a passage. A reviewer opens the passage to check a proposed claim or topic. | A person claim records the person, process, environment, role and supporting quotation. Topic mentions can identify a project, department, technology or decision. Exact-quote checks tie an item to text. A reviewer decides whether the interpretation is sound and can correct a person claim or reject an item. [Claim extraction and review](backend/knowledge.py) · [Topic mentions](backend/context_mentions.py) |
| **5. Search — original passages** | Enter a phrase such as “backup timestamp.” | The embedding model converts the query into a list of numbers representing its meaning. Qdrant finds similarly represented passages. Search returns original text so a reader can examine the wording directly. [Retrieval](backend/retrieval.py) |
| **6. Ask — questions with citations** | Ask “What should we check first before an Atlas production rollback?” | Retrieval-augmented generation (**RAG**) first retrieves up to five relevant passages. The backend sends those passages and the question to the local model, then checks citation IDs and quoted text. If semantic retrieval fails, Ask can use keyword matching. If generation or citation validation fails, the user can inspect the passages. [Question answering](backend/assistant.py) |
| **7. Expertise — who did what** | Look up evidence for a person or process in the selected project. | The view keeps performers, observers and other roles distinct and shows supporting sources. Someone who watched a rollback may be a useful contact, but that observation alone contributes zero to the performer count. Text names should be checked where two employees share a name. [Evidence records](backend/knowledge.py) |
| **8. Graph — relationships and their evidence** | Select a person or process in **Graph**, then open a supporting passage. | Neo4j connects textual person mentions to processes in specific environments through source claims. The diagram groups connections, while the evidence list retains individual roles and quotations. Separate topic mentions help readers explore context. A department mentioned in a note does not by itself establish an employee’s department. [Graph synchronization](backend/graph.py) · [Graph explorer](frontend/src/GraphExplorer.tsx) |
| **9. Risks — continuity checks** | A reviewer marks a process and environment as critical, for example database rollback in production. | Rules count distinct names with active **performed** evidence for that pair. Zero means coverage is unknown, one flags a single practitioner, and two or more indicate multiple evidenced practitioners. A separate rule checks for a current approved runbook. Unreviewed claims can affect the count, so inspect the evidence before acting. [Risk rules](backend/knowledge.py) |
| **10. Documentation — runbooks and approval** | Create a draft from a risk, verify the steps, link the source versions, save, and submit for review. | The draft starts as a template assembled from available evidence. A reviewer approves or rejects a submitted version. Review history identifies the version and actor. A pending, replaced or deleted linked source can prevent a runbook from satisfying the documentation check. [Review workflow](backend/documentation.py) · [Linked-source interface](frontend/src/RunbookSources.tsx) |
| **11. Overview — monitoring** | Select a project and open **Overview** before a handover or review meeting. | The dashboard summarizes critical-process coverage, approved documentation, unreviewed evidence and pending replacements. The figures describe the project’s recorded evidence. A low count gives the team a question to investigate. [Overview screen](frontend/src/Overview.tsx) |

## Architecture and technology stack

```mermaid
flowchart TD
    U[Team member or reviewer] --> UI[React workspace]
    UI -->|Project requests| API[FastAPI backend]
    F[Folder importer] --> S[(SQLite)]
    API -->|Sources, access and review history| S
    API --> P[Background processing]
    P -->|Read and update source versions| S
    P -->|Extract claims and embed passages| O[Ollama]
    P -->|Index passage vectors| Q[(Qdrant)]
    P -->|Sync source-backed relationships| N[(Neo4j)]
    API -->|Search by meaning| Q
    API -->|Embed queries and generate answers| O
    API -->|Load graph| N
```

| Layer | Technologies used | Responsibility and connection |
| --- | --- | --- |
| Browser interface | React 19, React DOM, TypeScript, CSS, Vite 6 and npm | Renders the workspace. During local development Vite serves the UI on port `5173` and forwards `/api` requests to the backend. [Package manifest](frontend/package.json) · [Proxy configuration](frontend/vite.config.ts) |
| Application API | Python, FastAPI, Pydantic, Uvicorn, python-multipart | Uvicorn serves FastAPI on port `3000`. The backend validates requests, checks access and accepts file uploads. [Application entry point](backend/main.py) · [Python dependencies](backend/requirements.txt) |
| Document readers | pypdf, python-docx and Python text/email handling | Extract readable document contents for passage storage. A scanned PDF needs external optical character recognition (OCR) to provide text. [Readers and ingestion](backend/sources.py) |
| Authoritative application records | SQLite through Python’s sqlite3 | Holds project memberships, source versions, passages, evidence, critical-process settings and runbook history. The normal workspace uses `data/knowledge.sqlite3`. [Storage and access](backend/sources.py) |
| Local AI inference | Ollama, default language model `qwen3:8b`, embedding model `nomic-embed-text` | The language model interprets passages and drafts answers. The embedding model produces vectors for indexing and queries. The backend calls Ollama over local HTTP. [Extraction](backend/knowledge.py) · [Embeddings](backend/retrieval.py) |
| Semantic index | Qdrant, Docker volume, HTTP on port `6333` | Stores passage vectors for similarity search. Matching identifiers let the backend check results against active project passages in SQLite. [Retrieval implementation](backend/retrieval.py) |
| Relationship store | Neo4j 5 Community, Cypher, Docker volume | The backend submits Cypher via Neo4j’s HTTP interface on port `7474`. Compose also exposes the Bolt port `7687`. Graph entries retain source evidence for inspection. [Graph client](backend/graph.py) · [Service configuration](compose.yaml) |
| Runtime and checks | WSL Ubuntu, Bash launchers, Docker Compose, Python unittest, TypeScript compiler and Vite build | Launchers coordinate local services. Automated checks cover application behavior, with optional integration checks using actual model, vector and graph services. [Launcher](scripts/start.sh) · [Live checks](scripts/check_live_features.py) · [Tests](tests/) |

### How the modules link together

Follow one release email. **Sources** stores its project, document version and passages in SQLite. For **Search**, the backend embeds those passages and indexes them in Qdrant. For **Expertise** and **Graph**, extraction creates quoted claims from the same passages and graph synchronization publishes their relationships to Neo4j. These are two ways to use the same source. A question in **Ask** uses the passage retrieval path, so answering a question does not require traversing the graph.

**Risks** reads active claims for each critical process and checks approved documentation separately. **Documentation** records the versions of linked sources so a later change can reopen the documentation gap. **Overview** summarizes the current project state. This gives the reader a path from a dashboard finding back to a specific claim, source version and passage.

For the first run, follow the installation steps below. For an examiner walkthrough with fictional data, use the [presentation guide](PROJECT_GUIDE.md). For report structure and oral examination questions, see the [EDI report and viva guide](EDI_REPORT_AND_VIVA.md).

## Set up on WSL Ubuntu

Run these commands from the project root in WSL Ubuntu 24.04.

```bash
sudo apt update
sudo apt install -y python3 python3-venv curl
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
export EDI_DEMO_PASSWORD='choose-a-local-demo-password'
```

Install Node.js/npm in WSL and run `cd frontend && npm install` once. Docker Desktop must have WSL integration enabled. Install Ollama and pull `qwen3:8b` and `nomic-embed-text` if they are not already available; the launcher reports missing models but does not download them automatically.

```bash
ollama pull qwen3:8b
ollama pull nomic-embed-text
```

These downloads are approximately 5.23 GB and 274 MB respectively; their sizes may change between versions.

## Start the local demo

### Prepare an isolated Atlas exam demo

After setup, stop any app already using ports 3000 or 5173 in its own terminal. Then start a new fictional demonstration:

```bash
cd ~/ai-knowledge-loss-prevention
bash scripts/exam-demo.sh new
```

The command prints an ID, creates a fresh SQLite database under `data/exam_demos/`, and uses a unique Qdrant collection and Neo4j namespace. It does not modify the normal application database or existing demo runs. Keep the printed ID to resume the same run later:

```bash
bash scripts/exam-demo.sh resume YOUR_DEMO_ID
```

Each `new` starts a separate run, rather than deleting or resetting old data. It uses the same configured services and local demo password as `scripts/start.sh`. Open `http://127.0.0.1:5173`, enter the username `reviewer`, and on **Sources** select **Process all sources**. Wait for completion to index passages and synchronize the graph. The three initial Atlas documents contain five pre-reviewed fictional claims, deliberately seeded from exact source quotes. They are marked as already extracted; they are **not model-generated**. New uploads use normal model extraction, which must be reviewed for correctness. The initial critical production rollback should show one practitioner, Meera, and an open documentation gap; Dev is an observer.

For the live scenario, ask about the backup timestamp and inspect the citation. Then upload `data/demo/later/handover_update.txt`, process it, and review Sana's staging and Meera's reviewer roles before comparing them with production. Create a draft from the documentation gap, upload the fictional `data/demo/later/reviewer_note.md`, and add its verified details to the draft. Save the draft and use **Link another source** to link the note before submitting and approving it. Approval addresses the documentation gap, not the production practitioner count. Model answers, citations, and newly extracted claims still need verification. This setup does not yet guarantee that every model response or the full five-minute workflow succeeds on every run.

To reset the demonstration, stop the app and run:

```bash
bash scripts/exam-demo.sh reset
```

Reset creates a fresh, isolated demo with a new ID. It does not delete previous demo data or the normal workspace; use the printed ID to resume the new run. If the process reports an occupied port, stop the existing backend/frontend first; it will not switch an existing backend to the demo database.

### FF180 module status

| Synopsis module | Current implementation | Remaining limitation |
| --- | --- | --- |
| Data collection | Browser upload and an optional polling folder importer for text, Markdown, text-based PDF, DOCX and exported EML. Uploads queue processing automatically; the watcher can opt into the same behavior. | No direct email, chat or repository connectors; the watcher needs a separate terminal. |
| Knowledge extraction | A local LLM extracts source-backed person, process, environment and role claims, plus project, department, technology and decision mentions. Reviewers can correct or add person claims and review topic mentions. | Exact quotes do not prove the model interpreted the text correctly; extraction may miss information. |
| Knowledge graph | Neo4j stores evidence links between people and processes and source-linked topic mentions; Graph shows the person/process diagram and topic evidence. | Topic mentions do not imply membership, usage or other relationships; names are text mentions rather than verified identities. |
| Expertise mapping | Expertise view shows claims, sources and distinct roles per project. | Names are textual mentions rather than verified identities; contribution and communication analysis are limited to supported claims. |
| Knowledge risk detection | Critical processes have separate practitioner and approved-documentation coverage rules with evidence. | Rules do not predict employee departures; unreviewed model claims can affect results. |
| Documentation recommendation | Missing approved runbooks are flagged; a source-based draft can be edited, reviewed and approved. Additional source versions can be linked for change tracking. | Drafts are templates, not model-generated procedures. Text citations are not automatically converted into links, and older unlinked sources cannot be tracked. |
| Conversational assistant | Project-scoped semantic retrieval and local model answers with validated source citations. | Keyword and passage fallbacks apply when services fail; citation validation does not prove answer correctness. |
| Monitoring dashboard | Overview summarizes practitioner evidence, approved runbooks, unreviewed claims and pending source replacements using project data. | Counts reflect critical process/environment pairs and available evidence, not all organizational knowledge; this is not an enterprise real-time analytics dashboard. |

Run the small fictional extraction evaluation against the configured local Ollama model with:

```bash
python -m backend.evaluate
```

It reports exact-match claim counts, invalid quotes, and rule-based risk classifications for eight labelled fictional cases. This is a small diagnostic set, not a statistical accuracy estimate. Process-name synonyms count as mismatches, and an exact supporting quote does not prove a claim's interpretation is correct.

To evaluate retrieval against five labelled questions and the three fictional Atlas sources, with Ollama and Qdrant running:

```bash
python -m backend.evaluate_retrieval
```

This uses a temporary SQLite database and creates a uniquely named Qdrant collection, which it removes afterward. On 11 December 2026, one local `qwen3:8b` run matched **12/12** labelled claims and **8/8** derived risk classifications on the eight cases. On 10 December, a `nomic-embed-text` retrieval run returned the labelled source first for **5/5** questions and within the top three for **5/5**; there were only three candidate sources. These examples are small and fictional, model output can vary, and the figures do not establish real-world accuracy. Review extracted claims against their sources.

Verification evidence by module: data collection and versioning are covered by `tests/test_sources.py` and `tests/test_folder_sync.py`; extraction and risk by `tests/test_knowledge.py` and `backend.evaluate`; graph by `tests/test_graph.py` and the optional real Neo4j test `tests/test_context_graph_integration.py`; expertise and review by `tests/test_claim_review.py`; documentation by `tests/test_documentation.py`; assistant and access by `tests/test_assistant.py`; retrieval by `backend.evaluate_retrieval`; and dashboard and end-to-end behavior by the browser exam scenario. Most automated tests use mocks and temporary databases; real-service tests are opt-in. See [PROJECT_GUIDE.md](PROJECT_GUIDE.md) for a plain-language explanation and demonstration script.

With Qdrant, Neo4j and Ollama running, the opt-in examiner integration test exercises the fictional Atlas workflow and a new person/process through actual extraction, retrieval, graph synchronization and risk detection:

```bash
source .venv/bin/activate
export EDI_NEO4J_PASSWORD='local-demo'  # Use your configured Neo4j password if different.
EDI_REAL_EXAM_TEST=1 python -m unittest -v tests.test_exam_live
```

It uses a temporary SQLite database and uniquely named Qdrant collection and Neo4j namespace, then removes the collection and graph nodes created by that test. It calls the real local model, so its results may vary. A run passed on 11 December 2026. See [EDI_REPORT_AND_VIVA.md](EDI_REPORT_AND_VIVA.md) for a report draft, slide outline, and viva questions; add your actual student and guide details and follow your institute's submission format.

To run the broader real-service feature checks, with the same services and password configured:

```bash
python -m scripts.check_live_features
```

This runs isolated checks for source replacement, cited question answering, graph retirement, automatic graph updates, multipart uploads, folder watching, the examiner workflow and topic review. It creates uniquely named temporary test collections and graph namespaces and removes those it creates. The local language model may produce different outputs between runs.

### Standard local workspace

After the first-time setup, run this in WSL from the project folder:

```bash
cd ~/ai-knowledge-loss-prevention
bash scripts/start.sh
```

Open http://127.0.0.1:5173, enter the username `reviewer`, and use the configured demo password. If neither password environment variable has been set, the launcher uses `local-demo` for demo sign-in and Neo4j. This is for local use only. To use existing different credentials, export `EDI_DEMO_PASSWORD` and `EDI_NEO4J_PASSWORD` before starting. An existing Neo4j data volume keeps its original password: setting a different environment variable does not reset it.

The launcher starts or reuses this project's Qdrant and Neo4j containers, starts Ollama if needed and available, and starts the backend and frontend. It checks backend sign-in, the frontend proxy, Qdrant, Neo4j authentication, the backend-to-graph connection, Ollama, and the configured model names. It does not import or reset demo data. It reports unavailable dependencies without claiming they are ready. Existing app processes and containers are reused, not replaced; if a port belongs to an unrelated service the launcher stops with an error. Keep the terminal open. Ctrl+C stops only backend, frontend, or Ollama processes started by this launcher; Docker services and previously running processes remain running.

To check services without starting anything:

```bash
bash scripts/start.sh --check
```

If a backend is already running with different settings, stop it in its own terminal or provide the matching password before retrying. A frontend started separately may use a different API proxy; the launcher checks that the expected API route responds, but does not change that frontend's configuration.

## Start the backend manually

Run this command from the project root with the virtual environment active.

```bash
python -m uvicorn backend.main:app --host 127.0.0.1 --port 3000
```

## Verify over HTTP

Run this command in a second WSL terminal.

```bash
curl --fail-with-body -i http://127.0.0.1:3000/health
```

Expect HTTP `200 OK` and the JSON body `{"status":"ok"}`. The endpoint checks that the API process is responding.

API documentation is at http://127.0.0.1:3000/docs. The built-in users are `atlas` (Atlas member), `borealis` (Borealis member), and `reviewer` (the administrator). They share `EDI_DEMO_PASSWORD`. Employees created by the administrator have their own passwords, stored as salted PBKDF2 hashes. Sessions are held in memory and disappear when the process restarts. This is still local-demo authentication: do not expose the service publicly or treat it as production identity management.

### Create projects and employees

For a workspace that persists between ordinary app restarts, use `bash scripts/start.sh`; do not use `exam-demo.sh new` each time, because every new exam demo is a separate database. Existing exam demos can be resumed by their printed ID.

1. Sign in as `reviewer` and open **Manage** in the sidebar. Only this local administrator can manage projects and employees.
2. Enter a project name and optional description, then select **Create project**.
3. Under **Add employee**, enter the person's name, a unique username, optional title and department, and an initial password of at least eight characters. Select **Add employee**.
4. Under that employee, select a project and the **Member** or **Reviewer** role, then select **Assign or update role**. Repeat for additional projects. Use **Remove access** to revoke one assignment; the backend checks changes immediately. The employee can sign in using their own username and password. Someone with no project assignments can use **Refresh access** after an assignment.
5. **Edit profile** changes the name, title, or department; setting a new password there ends that employee's existing sessions. Do not share passwords through unsecured channels.

A member can access only assigned projects. A project reviewer can also review claims, mark critical processes, and approve runbooks. Directory management remains with `reviewer`. Employee profiles and project assignments do not automatically prove a person performed a process: add source evidence and review it in Expertise. Names in extracted evidence are text and are not automatically matched to employee identity records.

To run the preliminary frontend in a second WSL terminal:

```bash
cd ~/ai-knowledge-loss-prevention/frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173 and sign in using the demo password set in the backend terminal. The frontend proxies API requests to port 3000. To enable extraction, run Ollama locally with `qwen3:8b` installed, or set `EDI_OLLAMA_MODEL` and `EDI_OLLAMA_URL` for the backend. Model-generated claims need human review: exact-quote validation confirms the quote exists, but does not prove that the model assigned the correct role, process, or environment.

Import the supplied initial documents with:

```bash
python -m backend.import_folder --project Atlas data/demo/initial
python -m unittest discover -s tests -v
```

Folder and browser uploads currently use different source identities. Importing the same file by both paths creates separate source records. The `stored` status does not mean a source has been indexed; explicitly re-index after imports or edits. Source versions and deleted records remain in SQLite.

### Watch a folder

Run the watcher in its own WSL terminal; leave it open while you work:

```bash
cd ~/ai-knowledge-loss-prevention
source .venv/bin/activate
python -m backend.import_folder --project Atlas data/demo/initial --watch --interval 15
```

It scans the immediate folder every 15 seconds for UTF-8 text, Markdown, text-based PDF, DOCX, and exported EML files. It prints a JSON summary for each scan. Unchanged files do not create new versions or trigger model calls. File-read or parsing failures leave the old version active and are retried on the next scan. Symlinks and subfolders are not imported. Stop the watcher with Ctrl+C; it is not a background service and does not run while the terminal or WSL is closed.

By default, removing a file from the folder does not remove its source record. To also retire records for absent files from **this exact project and folder**, explicitly add `--delete-missing`. This performs a recoverable soft deletion in SQLite, not a filesystem delete. A scan with an unreadable file, a missing folder, or other error skips all removals. The watcher stops importing if the watched directory is replaced during its session; verify the directory and restart it. Only use `--delete-missing` with a reliably mounted folder: an empty or wrong folder at initial startup can cause its previous records to be retired. Folder uploads and records from other folders or projects are not removed.

By default, the watcher updates SQLite storage only. After new or changed files, open **Sources** and select **Process all sources** to run passage indexing, evidence extraction, and graph synchronization as one background job. The separate **Extract evidence**, **Index active sources**, and **Sync and load graph** actions remain available. Replacements are staged until indexing succeeds: the previous active version, its evidence, and any existing search vectors remain available in the meantime. The interface warns that results and risks still reflect that older version. Indexing activates the replacement, after which evidence extraction and graph synchronization should be run. New documents with no previous version still require indexing before semantic search can find them.

To opt into automatic processing for a watched folder, start the app in one terminal and run the watcher in another, from the same project directory:

```bash
cd ~/ai-knowledge-loss-prevention
source .venv/bin/activate
export EDI_DEMO_PASSWORD='local-demo'
python -m backend.import_folder --project Atlas data/demo/initial --watch --interval 15 --process
```

Use the actual configured demo password instead of `local-demo` if it differs. The backend and watcher must use the same `EDI_SQLITE_PATH` (or both use the default); for an isolated exam demo, export that demo's SQLite path in the watcher terminal as well. The watcher verifies the checkout, signs in as the local demo reviewer, and compares the configured database identities before importing. It connects only to `127.0.0.1`, port 3000 by default; `--backend-port` selects another local port. If the backend is unavailable, sign-in fails, or databases differ, no scan occurs and the watcher retries on the next interval.

The watcher queues one processing job at startup and after successful new, changed, or explicitly retired files. If a job is already running, it waits and queues a follow-up when possible; unchanged scans do not repeatedly queue jobs. Job status and errors appear in the watcher output and in **Sources**. Completed jobs with errors are reported and are not retried endlessly; resolve the issue and use **Run processing again**, or restart the watcher. The watcher is a separate process and works only while its terminal, WSL, and the backend are running. Browser uploads use their own automatic processing queue and do not depend on the watcher.

### Background processing

In **Sources**, uploading a new or changed file requests processing automatically. A request is stored with the source update; if another job is running, a follow-up job is scheduled when it finishes. Pending upload requests are recovered on backend startup. An unchanged upload does not normally trigger another job. If scheduling fails, the file is still saved and the interface asks you to select **Run processing again**. To disable automatic browser-upload processing, set `EDI_AUTO_PROCESS_UPLOADS=0` in the backend environment before starting it.

The panel displays the current stage, per-source results, and any errors. You can also select **Process all sources** manually. Indexing runs first to activate staged replacements, then extraction runs for active versions and the graph is synchronized. If a step fails, the job continues with independent steps and reports `completed with errors`; correct the unavailable service or other problem and use **Run processing again**. An indexing failure leaves pending replacements inactive. Completed jobs with errors are not retried automatically in a loop. Unchanged source versions that were already extracted do not trigger another language-model extraction. Search indexing currently re-embeds all active and pending passages each full run, which can take time after frequent uploads.

Removing a source in the browser or adding, accepting, correcting, or rejecting evidence queues a graph-only update. This update does not re-embed passages or call the language model. If another job is running, a follow-up is queued; pending requests are recovered on backend startup. The change remains saved if scheduling fails, and the interface reports that graph synchronization needs attention. An unavailable Neo4j service produces a job error; fix it and select **Sync and load graph** or retry processing. Set `EDI_AUTO_GRAPH_SYNC=0` before starting the backend to disable these automatic graph-only updates. Folder-watcher removals still use the watcher's optional `--process` workflow.

If source versions or evidence change during a run, the job asks for another run. If the backend stops while processing, the job is marked interrupted after its previous local process has ended and can be retried. The existing demo launcher runs one backend process; multiple application workers and multiple hosts are not supported. Some invalid model-generated claims may be rejected while other claims are saved; extraction for that source version is then considered complete. Review the source and use **Add missing evidence** if needed. A completed job confirms that its processing steps ran; it does not establish that the model extracted the correct person, role, process, or environment.

## Review extracted evidence

The **Overview** screen summarizes critical process/environment pairs by practitioner evidence and approved-runbook status. It shows unreviewed claims and replacements waiting for indexing, provides links to review evidence or open sources, and lists up to five critical processes ordered by practitioner coverage. Zero evidenced performers means coverage is unknown. Unreviewed model claims can affect the counts. While the app is open, it checks processing status and refreshes the overview when a job finishes; service errors are reported rather than shown as confirmed zeroes.

Open **Expertise** as the `reviewer` user to inspect each claim against its source passage. Use **Review or correct** to adjust the person, process, environment, role, or exact supporting quote, then accept it or reject it with a reason. **Show rejected claims** makes rejected records available for review again. Rejected claims do not appear in the graph or risk calculations. A reviewer can use **Add missing evidence** to select a source and passage and enter a claim the model missed; the quote must occur exactly in that active passage. The system records who reviewed each claim, the decision, previous and new fields, and the time. These are local demo identities, not verified individual accounts.

Existing model-extracted claims start as **unreviewed** and still affect risk counts; the Risks screen flags evidence that needs review. Exact quotes establish where text came from, not whether the claim correctly interprets it. Reviewers must verify the role, person, environment, and process against the passage. Rejected claims are filtered from the graph; review changes normally queue a graph-only sync. Existing draft runbooks remain text snapshots and must be reviewed separately.

## Raw semantic search

Install and start Docker Desktop with WSL integration enabled, then run in WSL:

```bash
ollama pull nomic-embed-text
docker compose up -d qdrant
```

The `nomic-embed-text` model download is approximately 274 MB. The existing Ollama server must be running. Restart the backend after updating its code, sign in, open **Search**, select **Index active sources**, then enter a question. Search results are passages, not LLM-generated answers. Re-index after adding or replacing sources. Results are checked against active SQLite versions, so replaced or deleted passages are excluded even if old vectors remain in Qdrant. A search only considers the top 100 vector hits before filtering stale entries, so old vectors can reduce recall as data accumulates. The current manual indexing re-embeds every active chunk on each run.

Qdrant uses a persistent Docker volume. Do not delete that volume to reset the project. If you change embedding models, set a new `EDI_QDRANT_COLLECTION` before indexing: collections do not record the model identity. The application is designed for local use only.

## Knowledge graph

With Docker Desktop and WSL integration running, start Neo4j and set its password for the backend. The following example is for local demo use only:

```bash
export NEO4J_AUTH='neo4j/local-demo'
docker compose up -d neo4j
export EDI_NEO4J_PASSWORD='local-demo'
export EDI_DEMO_PASSWORD='local-demo'
python -m uvicorn backend.main:app --host 127.0.0.1 --port 3000
```

Use your own password in both environment variables if creating a new Neo4j data volume. The first Neo4j startup initializes that password; changing `NEO4J_AUTH` later does not reset a password in an existing volume. Keep credentials outside Git. The service listens on localhost. Wait for Neo4j to start before using Graph.

After processing sources, open **Graph** and select **Load graph**. If it needs a manual update, select **Sync and load graph**. Select a person or a process/environment in the diagram to narrow the evidence list, then open a source passage to verify the role and context. A line groups connections; individual roles and independent source claims are shown in the evidence list. Use **Show all evidence** to clear the selection, or **Filter by process** to narrow the graph. The diagram displays up to the first 30 people and 30 process/environment combinations; the evidence list still includes all matching claims. Identical names are grouped as textual mentions, not verified identities. The model can misclassify roles or environments, and process matching is exact apart from whitespace and letter case.

Below the diagram, source-backed mentions of projects, departments, technologies and decisions appear separately. They show the exact quote and link to the passage; a reviewer can accept or reject each mention. A rejected mention is excluded from the active graph, with its review history retained. These mentions alone do not establish a relationship such as a person's department. New source processing extracts both person claims and topics. For an older source that was processed before this feature, select **Find topics** in Sources; this calls the model again without replacing reviewed person claims. Wait for the graph update, then load or sync the graph. Exact text validation does not guarantee that a category is correct, and some mentions may be missed.

Graph synchronization occurs during **Process all sources** or the optional automatic watcher workflow; it can also be started manually with **Sync and load graph**. After extracting, editing, or deleting sources, synchronize again. The API filters out stale evidence against active SQLite source versions even before synchronization, but Neo4j's stored active flags are updated only on the next sync. Retired evidence is retained in Neo4j for audit. Set a distinct `EDI_GRAPH_NAMESPACE` if sharing a Neo4j server across separate installations.

## Ask questions

After indexing sources, open **Ask** and enter a project question. Answers are labelled as model-generated and link to the exact cited passage. Citation IDs and quoted text are checked against retrieved, active sources, but this does not prove the model's answer is correct: read the source before relying on it. If the embedding service or Qdrant is offline, Ask falls back to simple keyword matching and labels it accordingly. If the generation model is offline or returns invalid citations, the interface shows the retrieved passages instead. Shell-command questions only return source text explicitly formatted as a code block or shell prompt when the passage contains all the question's specific terms. This conservative matching can miss relevant commands, and matching terms do not prove a command applies; inspect the source and obtain an approved procedure before running it.

## Documentation review

Mark a process and environment critical from **Risks** using the reviewer account. Create a runbook draft from its documentation gap or in **Documentation**. The draft is a template assembled from matching extracted claims, not an LLM-generated procedure. Review its sources, replace every `[NEEDS REVIEW]` placeholder with verified information, save a new version, and submit it. A reviewer can approve or reject a submitted version; rejection requires a comment. The history records the actor and version. An approved runbook closes the documentation finding only for its exact project, process and environment; it does not add a practitioner. The fictional `data/demo/later/reviewer_note.md` provides example review details but deliberately omits any restore command.

For newly created drafts, the system records the source versions used to assemble the initial draft. When you add information from another document, save the content, then select that document under **Linked sources → Link another source**. Each linked source appears with its status and a link to its first passage; the attachment is recorded in review history. A source with a pending replacement cannot be linked until processing finishes.

Approval is blocked if a linked source is deleted, replaced, or has a replacement waiting for indexing; process the latest source and create a new draft for review. If a linked source changes after approval, that runbook remains in the history but no longer closes the documentation finding by itself. Text citations are not automatically linked, and older drafts may lack source links. Link all relevant documents and review them against the latest sources before approval. The workflow checks that the placeholder marker has been removed; reviewer judgment is responsible for procedure accuracy and completeness.

## Project layout

```text
.
├── .gitignore
├── backend/              # API, processing, RAG, graph, review, launcher
├── frontend/src/         # React and TypeScript interface
├── data/demo/            # Fictional demonstration documents
├── data/evaluation/      # Small labelled evaluation cases
├── scripts/              # WSL startup and demo commands
├── tests/                # Automated checks and opt-in integrations
├── compose.yaml          # Qdrant and Neo4j services
├── PROJECT_GUIDE.md      # Explanation and presentation script
└── README.md             # Setup, module status and limitations
```
