# AI Knowledge Loss Prevention System

## EDI project report draft

**Institute:** Vishwakarma Institute of Technology, Pune  
**Project title:** AI Knowledge Loss Prevention System using Large Language Models and Knowledge Graphs  
**Student, guide, class, division, and academic year:** Fill these in with your actual details before submission.

### Abstract

Organizations retain important process knowledge in documents, email exports, and meeting notes. When this information is difficult to find or is supported by only one practitioner, work may be disrupted when that person is unavailable. This project presents a local prototype that imports project documents, extracts source-backed knowledge using a large language model, represents evidence in a knowledge graph, and highlights practitioner and documentation gaps. A retrieval-augmented assistant answers questions using retrieved passages and supplies source citations. Users can review extracted claims and maintain versioned runbooks. The prototype is demonstrated using fictional project data; its model output requires human verification.

### Problem statement and objectives

The problem is to make critical knowledge visible, traceable, and easier to preserve. The prototype aims to:

1. Collect and version project documents and make their passages searchable.
2. Extract people, processes, environments, roles, and other source-backed topic mentions.
3. Show evidence in a knowledge graph and identify critical processes with limited practitioner coverage.
4. Distinguish missing documentation from a lack of practitioner evidence.
5. Answer project questions using retrieved source passages and citations.
6. Support human review, version history, and approval of handover runbooks.

### Scope and users

The prototype is designed for a single laptop running Windows with WSL Ubuntu. It supports built-in demo accounts and administrator-created employee accounts. The administrator can create projects and assign employees as members or reviewers. A project reviewer can mark processes critical, review evidence, and approve runbooks. Employees can access their assigned projects. Files supported include UTF-8 text, Markdown, text-based PDFs, DOCX, and exported EML. Chat, repository, and email material can be supplied through supported exports. It is not an enterprise identity or access-management system.

### System architecture

```text
Browser (React + TypeScript + Vite)
                |
             FastAPI
       /          |          \
  SQLite       Ollama       Neo4j
  records      LLM and      evidence graph
  reviews      embeddings
                   |
                 Qdrant
             passage vectors
```

SQLite stores source metadata, versions, chunks, extracted claims, processing records, review events, and runbooks. Ollama serves the configurable language and embedding models. Qdrant stores passage vectors for semantic retrieval. Neo4j holds source-backed evidence links. The backend authorizes access by project and orchestrates the processing steps.

### Methodology

1. A user uploads a file or imports it from a folder. The backend extracts text, tracks source identity and content hash, and divides text into traceable passages. Unchanged sources are not repeatedly extracted.
2. The local language model proposes structured claims for a person, process, environment, role, and exact quote. The backend validates format and quote presence. Project, department, technology, and decision mentions are stored separately with source evidence.
3. The embedding model converts passages to vectors. Qdrant retrieves similar passages for a search or question. The language model generates an answer from retrieved passages, and the backend checks citation identifiers and quoted text.
4. Neo4j represents people, processes, evidence and source-linked topic mentions. Source changes retire outdated evidence from active results.
5. A reviewer marks a process and environment critical. The system counts unique evidenced performers. Zero means coverage is unknown; one produces a dependency finding. An approved runbook is assessed separately.
6. A user creates and edits a source-based runbook draft. A reviewer can approve or reject the submitted version. Linked source versions help detect changes that affect an approved runbook.

### Technology stack

| Component | Technology and purpose |
| --- | --- |
| Interface | React, TypeScript, and Vite |
| Backend | Python and FastAPI |
| Application database | SQLite |
| Knowledge graph | Neo4j |
| Vector database | Qdrant |
| Local model runner | Ollama |
| Extraction and answer model tested | `qwen3:8b` |
| Embedding model tested | `nomic-embed-text` |
| Supporting services | Docker Compose |

### Demonstration and verification

In the fictional Atlas scenario, Meera performed a production database rollback and Dev observed it. The system reports one evidenced production practitioner and a missing approved runbook. A retrieved answer identifies the backup timestamp as the first check and links to the email passage. A staging exercise involving Sana does not increase production coverage. After a reviewer edits and approves a runbook, the documentation finding closes while the production dependency remains.

An automated suite reported 78 passed and 8 skipped optional integration tests; the frontend production build passed. The eight opt-in real-service checks were run separately in a previous verification, covering source replacement, cited answers, graph updates, uploads, folder watching, topic review, and the examiner workflow. On a small fictional set, one extraction evaluation matched 12 of 12 labelled claims and 8 of 8 derived risk classifications; one retrieval run returned the labelled source first for 5 of 5 questions. These are small diagnostic examples, not a general accuracy claim. For current instructions and more precise test details, consult `README.md`.

### Limitations and future work

The model can omit or misclassify evidence even when a quoted passage is real. Human review is required. Names are textual mentions rather than verified identities. Topic mentions do not by themselves establish membership or use relationships. Scanned PDFs require external OCR, and direct chat, email, and repository integrations are not included. Authentication is for a local demo. Larger labelled datasets, stronger identity management, direct connectors, additional observability, and deployment hardening would be future work.

### Conclusion

The prototype demonstrates how document ingestion, local language models, semantic retrieval, a knowledge graph, risk rules, and human review can support knowledge continuity. Its findings are evidence-assisted recommendations rather than verified organizational facts; practitioners must review the cited sources and procedures.

## Slide outline

1. **Title and team:** project title, your actual name, guide, and institute details.
2. **Problem:** important knowledge is scattered and can depend on a single person.
3. **Objectives:** collect sources, map expertise, find risks, answer with evidence, preserve runbooks.
4. **Architecture:** browser → FastAPI → SQLite, Ollama, Qdrant, and Neo4j.
5. **Pipeline:** ingest → chunk → extract and review → index and graph → risk and RAG.
6. **Atlas example:** Meera performed production rollback; Dev observed; the system finds one evidenced performer and missing documentation.
7. **Live demonstration:** risk → question and citation → graph → staging upload → runbook approval.
8. **Verification:** automated checks, real service checks, and the small labelled evaluation, including their limits.
9. **Limitations and future scope:** human verification, local authentication, OCR and direct integrations.
10. **Conclusion and questions.**

## Viva questions and short answers

**What is knowledge loss?** Important working information becomes hard to access or use when it is scattered or known to too few people.

**What is RAG?** Retrieval-augmented generation first retrieves relevant passages, then gives them to a language model to help answer. This project displays citations to the retrieved passages.

**Why use Qdrant?** It stores vectors and searches for passages with similar meaning to a query.

**Why use Neo4j?** It stores and queries graph-shaped evidence linking people, processes and sources. The interface lets a user inspect those connections.

**Why also use SQLite?** SQLite stores application records such as source versions, claims, review events and runbooks. Neo4j is a projection of evidence for graph exploration.

**What is an embedding?** A numerical representation of text that allows similarity comparisons.

**What is a chunk?** A traceable part of a source document used for retrieval, extraction, and citations.

**How is a single-person risk calculated?** For a critical process and environment, the rule counts unique people with evidence of performing it. One creates a dependency finding; no performers means unknown coverage.

**Does an observer count as a practitioner?** No. Observed, owns, reviewed, documents, and performed are distinct roles.

**Does approving a runbook remove the dependency?** No. It can address the documentation finding for the matching process and environment; it does not create an additional practitioner.

**How do citations help?** They allow a user to open the exact source passage and version. A matching citation alone does not prove that the model interpreted the passage correctly.

**What happens if a source changes?** The replacement is staged until indexing succeeds. Active results then use the replacement and retire outdated evidence; other independent sources remain available.

**Can the model be wrong?** Yes. It can miss or misclassify claims, which is why the reviewer checks evidence and can reject or correct it.

**Is the demo production-ready?** No. It is a local prototype with demo authentication and documented integration and evaluation limits.
