# Project explanation and examiner demonstration

For a hands-on rehearsal with exact screen actions, expected observations, and explanations of the workplace decisions behind them, follow the [complete self-guided demo](DEMO_TUTORIAL.md).

## What problem does it solve?

Teams often keep important working knowledge in meeting notes, emails, and documents. If only one person knows a critical process, that knowledge may become difficult to recover when they are unavailable. Knowledge Lens helps a project lead find such gaps and preserve evidence in reviewed documentation.

It does this by collecting files, finding relevant statements, showing who performed a process, identifying coverage and documentation gaps, and answering questions with links back to the source. The system does not predict whether someone will leave the organization.

## Important terms

- **Source:** an uploaded or imported document. A changed file receives a new version.
- **Chunk or passage:** a smaller part of a source, stored with its source and version.
- **Evidence claim:** a statement such as “Meera performed a production rollback,” connected to an exact quote. The model can misinterpret a quote, so review matters.
- **Practitioner:** a person with evidence of performing the specified process in the specified environment. An observer, owner, or reviewer is shown separately and is not automatically a practitioner.
- **Critical process:** a process and environment marked important by a reviewer. Zero known performers means unknown coverage; one raises a dependency finding.
- **Runbook:** a written procedure. A draft must be checked, edited, submitted, and approved. Approval addresses the documentation finding; it does not create another practitioner.
- **LLM:** a large language model. Here Ollama runs the configurable `qwen3:8b` model locally to extract claims and compose answers.
- **Embedding:** a numerical representation of a passage. `nomic-embed-text` creates these representations so the system can find semantically similar text.
- **RAG:** retrieval-augmented generation. The app retrieves relevant passages from Qdrant and provides them to the LLM; the answer displays citations to source passages. A valid citation is not proof that the interpretation is correct.
- **Knowledge graph:** Neo4j stores source-backed links between people and process/environment pairs, and separate source-backed mentions of projects, departments, technologies, and decisions. A mention does not establish a person's membership or technology usage.

## How the pieces work together

1. React and TypeScript show the screens and send requests to the FastAPI backend.
2. The backend stores source versions, chunks, reviews, risks and runbooks in SQLite. Upload and folder import share the same ingestion process.
3. Ollama extracts structured evidence. The backend checks the shape and exact quote before saving it. Reviewers must check the meaning.
4. The embedding model and Qdrant support semantic passage search. Ask sends retrieved passages to the LLM and checks returned citation IDs and quotes.
5. Neo4j stores an evidence graph. On source changes, outdated evidence is retired while independent active evidence remains.
6. Rule-based risk checks use evidenced performers and approved documentation separately. A reviewer can inspect the evidence and approve a runbook.

## Start and present

Start Docker Desktop, open Ubuntu, and run:

```bash
cd ~/ai-knowledge-loss-prevention
bash scripts/exam-demo.sh new
```

Keep the terminal open. Visit http://127.0.0.1:5173, enter username `reviewer`, and use `local-demo` if no different demo password is configured. On **Sources**, select **Process all sources** and wait until it finishes. The initial three documents and five claims are fictional, pre-reviewed fixtures; uploaded documents use the model.

1. Open **Risks**. Explain that Meera is the one evidenced production rollback practitioner. Dev observed, so he does not count as a performer. The approved runbook is also missing.
2. Open **Ask** and ask: “What should we check first before an Atlas production rollback?” Open the citation. The source says to confirm the target backup timestamp.
3. Ask: “What exact shell command restores Atlas?” The initial sources do not specify it, so the system should report insufficient evidence.
4. Open **Graph**, select **Load graph**, and inspect Meera's and Dev's individual source claims.
5. Upload `data/demo/later/handover_update.txt` through **Sources** and wait for processing. Review the new claims: Sana performed a rollback in **staging**, while Meera reviewed it. This does not change the single-practitioner finding for **production**.
6. From the production documentation gap, create a draft. Upload `data/demo/later/reviewer_note.md`, inspect the fictional note, and add its verified checks to the draft. Save the draft, link the note under **Linked sources**, submit and approve it. The documentation finding closes, while the production practitioner finding stays open. The note deliberately does not supply a restore command.

For a Windows file chooser, the WSL command below prints a Windows-accessible path to the sample folder:

```bash
wslpath -w "$PWD/data/demo/later"
```

To restart the scenario from the beginning, stop the launcher with Ctrl+C and run `bash scripts/exam-demo.sh reset`. It creates a new isolated demo and retains earlier demo and normal workspace data. The ID printed at launch can be used with `bash scripts/exam-demo.sh resume YOUR_DEMO_ID`.

## Demo accounts

The built-in `reviewer` administrator can access both fictional projects and create additional projects and employee accounts under **Manage**. The built-in `atlas` and `borealis` users can access their respective projects. These three demo accounts share the configured demo password. Newly created employees have individual usernames and passwords and can access projects assigned to them as members or reviewers. Use `bash scripts/start.sh` for the normal persistent workspace; each `exam-demo.sh new` creates a separate demo workspace.

## Limits to explain honestly

The system is a local prototype. It imports supported exports rather than connecting directly to email, chat or repositories, and scanned PDFs require OCR outside the app. The model can miss, invent or misclassify information; exact quote checks and human review reduce but do not eliminate this risk. Person names are text, not verified identities. Runbook drafts are source-based templates, not fully generated procedures. The small fictional evaluation is a diagnostic, not a general accuracy guarantee. The shared demo password and local sessions are not suitable for public deployment.
