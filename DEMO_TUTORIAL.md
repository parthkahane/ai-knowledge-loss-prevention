# Give yourself a tour of Knowledge Lens

**Your role:** You are the release lead for a fictional project called **Atlas**. Meera, the engineer who normally restores the production database, will be on leave. Before she goes, your manager asks: **“Who else has done this, and where is the procedure we can rely on?”** Use Knowledge Lens to answer both parts. By the end, you should be able to show why writing a good procedure solves only one part of the problem.

Allow about 30–45 minutes for a first rehearsal, plus installation and local model processing time. Steps 1–10 form the main demonstration. The practice exercises afterward cover administration, ongoing imports, source changes, and evaluation. All names and operational examples in the walkthrough are fictional.

## 1. Start a practice workspace

On a new PC, complete [first-time setup](README.md#set-up-on-wsl-ubuntu) first. Start Docker Desktop, wait for its engine, and open Ubuntu. The last project check found that Docker’s Linux engine was unavailable, so check it before presenting.

```bash
cd ~/ai-knowledge-loss-prevention
docker info
ollama list
```

Docker should print a **Server** section. The model list should include `qwen3:8b` and `nomic-embed-text`. The first model reads and writes language. The second converts passages into numbers the system can compare for search. If Docker fails in Ubuntu, check Docker Desktop’s WSL integration for Ubuntu-24.04. If the models are missing, use the model download commands in the setup guide.

```bash
bash scripts/exam-demo.sh new
```

Copy the **demo ID** printed in the terminal. Leave this terminal open. Visit [Knowledge Lens](http://127.0.0.1:5173) on this PC. Sign in as `reviewer` with your configured app password (the launcher default is `local-demo`). Select **Atlas** in the project selector. The separate Neo4j password connects the backend to the graph database.

**What you just created:** An isolated practice workspace with three documents, five pre-reviewed claims, and one critical process. Those five claims are prepared examples. You will see new model extraction in step 7. A normal workspace started with `scripts/start.sh` can have different data.

## 2. Read the documents, then process them

Open **Sources**. Locate the three files below. You can also read their originals in the [initial demo folder](data/demo/initial/).

| Source | What it tells the team | Why it matters |
| --- | --- | --- |
| `release_meeting.txt` | Meera performed the production rollback. Dev observed it. | Both names occur in one note, but only one person did the work. |
| `release_email.txt` | Meera owns the process. The first check is to confirm the target backup timestamp. | This is your source for answering a new engineer’s question. |
| `deployment_guide.md` | Dev and Sana independently performed routine deployments. | They have experience with another task. Look carefully at the process before counting either person as a backup. |

Choose **Process all sources**. If a job already exists, the button may read **Run processing again**. Wait for completion and read its per-source results. **Indexing** makes passages searchable, **extraction** records claims linked to quotes, and **graph synchronization** updates the relationships in Neo4j. Already-extracted fixture documents can be skipped during extraction.

**Workplace equivalent:** A release lead collects meeting minutes, an email export and a deployment guide. They can now trace a handover decision back to the document that supports it. If processing reports errors, use the troubleshooting table below before presenting the affected feature.

## 3. Establish the baseline in Overview and Risks

1. Open **Overview**. Find the project summary for critical work, practitioner evidence, approved documentation, outstanding reviews and source replacements. A count gives the lead a reason to investigate.
2. Open **Risks**. Find **database rollback** in **production**. It is already marked critical in this demo. In an empty project, a reviewer can enter a process and environment and select **Mark critical**.
3. Write down your baseline: **one evidenced production practitioner, Meera; no current approved runbook**. Keep these two observations for step 10.

**How to interpret the rule:** Zero recorded performers means the team lacks evidence of coverage. One means a single documented dependency. Two or more means multiple people have supporting records. Only the **performed** role counts, and the project, process and environment must match. Ownership, observation, review and writing documentation describe other contributions. Unreviewed model claims can affect the count, so open the evidence before making a staffing decision.

**What to say:** “I can show one person who has done this in production. The records may be incomplete. My next step as a lead is to check the evidence and arrange a handover.”

## 4. Use Search to find the original wording

Open **Search**, enter `backup timestamp`, and choose **Search**. Look for the passage from `release_email.txt` that tells the team to confirm the target backup timestamp. Read it in context. If no passage appears, verify **Atlas** is selected and indexing completed. **Index active sources** runs the indexing step directly.

**What this feature does:** Semantic search compares the meaning of your query with the meaning of stored passages. Its output is source text. In an incident, this is useful when someone asks, “What did the release owner actually write?”

## 5. Use Ask to answer an onboarding question

Open **Ask** and try both questions in order.

| Type this question | What to look for | What you learn |
| --- | --- | --- |
| What should we check first before an Atlas production rollback? | The answer should identify the target backup timestamp. Open its citation and compare the answer with the passage. | A new engineer can get an explanation and see where it came from. |
| What exact shell command restores Atlas? | The initial documents supply no exact command. Inspect the response and supporting evidence. | When instructions are missing, ask an authorized practitioner for the approved procedure. |

**How RAG works here:** The system retrieves relevant project passages, passes them with your question to the local language model, and checks the returned citation identifiers and quotes. An exact quote can still be misinterpreted. If the screen says keyword fallback or only shows passages, describe the mode you actually saw. A model answer may use different wording each time.

## 6. Follow a relationship in Graph

Go to **Graph → Load graph**. Select **Meera**, then open a linked source passage under the diagram. Select **Show all evidence**, then select **Dev** or filter by **database rollback**. Find the observation claim and read its quote. If the graph needs updating, select **Sync and load graph**.

**How to read it:** A line groups connections. The evidence beneath it tells you which task, environment and role a document supports. A release manager could contact Dev about what he saw while still asking Meera to verify the production procedure. Identical text names can refer to different real people; an employee directory account alone does not verify a graph identity.

## 7. Upload a new handover and review the AI extraction

Before uploading, predict the result: **If Sana performs the task in staging, should the production practitioner count change?**

1. In **Sources**, upload [handover_update.txt](data/demo/later/handover_update.txt). If Windows opens a file chooser, run `wslpath -w "$PWD/data/demo/later"` in another Ubuntu terminal from the project root and paste the printed folder path into the chooser.
2. Wait for the automatic processing job. Open **Expertise** and find evidence from that filename. The source says Sana completed the database rollback in **staging** and Meera **reviewed** the exercise.
3. Open **Review or correct**. Compare person, process, environment, role and quotation with the visible passage. If supported, choose **Accept and save**. Correct a wrong field before accepting. To reject an unsupported claim, enter a reason and choose **Reject evidence**. **Review history** shows the recorded change.
4. If a supported claim is missing, choose **Add missing evidence**. Select the handover file, choose **Load passages**, select the right passage, enter the fields, copy the exact supporting quote and choose **Add accepted evidence**. Only add a claim that the passage supports.
5. Return to **Risks**. If the two handover claims are correctly recorded, the production count is still **one**. If it increased, inspect the roles and environments in Expertise.

**Workplace equivalent:** Staging is a rehearsal environment. Production serves actual users. Recording a rehearsal gives a lead evidence of training and a reason to plan the next supervised task. It does not establish that the trainee has already handled the live system.

**Also try topic review:** In **Graph**, inspect source-backed mentions of projects, departments, technologies or decisions when present. Open the quote before selecting **Accept mention** or giving a reason to **Reject mention**. For a source processed before topic extraction was available, use **Sources → Find topics** and reload the graph after synchronization. A mention of Atlas identifies a project in text; it cannot establish a person’s department.

## 8. Draft a runbook from the documentation gap

A **runbook** is a written procedure a colleague can consult. In **Risks**, select **Create runbook draft** for the production rollback finding. Open the draft in **Documentation** if needed. Starting from the risk carries the exact process and environment into the draft. You can also start one in **Documentation → Create draft**.

Read the sections for practitioners, supporting evidence, procedure and open questions. The starting text is a template assembled from recorded claims. It leaves missing instructions for a person to verify. In practice, this is what the lead would take to a handover meeting with Meera.

## 9. Edit, link evidence and make the review decision

1. Upload the [fictional reviewer note](data/demo/later/reviewer_note.md) through **Sources** and wait for processing. Read it yourself.
2. Reopen the production draft. For this exercise, document its scope as **handover checks**. Replace the draft markers with verified content. The note supports confirming the backup timestamp with the release owner, getting recovery-window approval, recording the backup identifier, and checking application health and data with the responsible owner after recovery.
3. Keep the open questions visible. The exact restore command, access requirements and verification thresholds still need an authorized practitioner. A reader should understand that the document cannot serve as a complete production recovery procedure.
4. Select **Save new version**. Under **Link another source**, choose `reviewer_note.md` and click **Link source**. A filename typed into the text alone does not create a version link.
5. Choose **Submit for review**. Read the linked sources and inspect **Review history**. For the fictional demonstration, approve the verified handover checks if the scope is clear. To demonstrate rejection instead, enter a specific comment and choose **Reject**. Continue to step 10 after approving a suitable version.

**Workplace equivalent:** A reviewer signs off on an identifiable version with evidence. If the document claimed to give a complete restore procedure despite the missing command, rejection with a specific comment would be the appropriate decision.

## 10. Answer the manager’s original question

Return to **Risks** and **Overview**. Compare the same Atlas process and environment with step 3.

| Question | At the start | After the handover upload and runbook approval |
| --- | --- | --- |
| Who has evidence of performing the production rollback? | Meera | Still Meera. Sana’s evidence is for staging. |
| Is there an approved matching document? | No | Yes, if the matching runbook was approved and its linked sources are current. |
| What should the manager do? | Arrange documentation and a backup practitioner. | Plan a supervised production handover and record who actually performs it. |

**Closing line for your presentation:** “The team now has reviewed handover checks. It still depends on one documented production practitioner. Here is the original passage that explains why.” Open the meeting-note citation as you say it.

## Practice exercises for the remaining features

### A. Create a project and test the three access levels

Stay signed in as `reviewer`, the built-in administrator. Open **Manage**, create a project named `Atlas Training`, and create two fictional employees with different passwords of at least eight characters. This practice project keeps account experiments separate from the Atlas scenario.

| Account | Assignment | What to try |
| --- | --- | --- |
| `reviewer` | Built-in administrator | Create the project, add employees and manage memberships. |
| `meera.shah` | Reviewer in Atlas Training | In **Risks**, mark a training process critical. Review evidence when available. |
| `dev.patil` | Member in Atlas Training | Upload a practice note and use Search or Ask after processing. |

Select the project and role for each employee and choose **Assign or update role**. Sign out and sign in as Dev. Check the project selector: an employee assigned only to Atlas Training should see only that workspace. Repeat as Meera and look for reviewer actions. These new accounts have separate logins from the people mentioned in the Atlas documents.

As admin, try **Edit profile** to update a title or department. A password reset ends that employee’s sessions. **Remove access** revokes one assignment. An employee with no project can sign in but needs an assignment to work; use **Refresh access** after reassignment. This resembles onboarding an engineer, moving them between teams, and removing access at the end of a rotation.

### B. Show what happens when evidence changes

After recording the result in step 10, make a separate working copy of `reviewer_note.md` outside the repository. Keep the same filename and add a fictional clarification. Upload this changed file to **Atlas** by the same browser upload method. A changed file becomes a replacement version. While indexing is pending, the previous active version serves search. Once indexed, inspect the new active version and revisit the approved runbook’s **Linked sources**. A stale link means the old approval alone no longer satisfies the documentation check. Create a fresh draft against the current evidence and review it.

To practice removal without disturbing that example, upload a separate disposable text file to **Atlas Training**, process it, then use **Remove** on that file. Check its old passage no longer contributes active evidence, and reload the graph after synchronization. In a workplace, this prevents a withdrawn instruction from continuing to support a decision.

### C. Import a folder as a team would import recurring handover notes

In a second Ubuntu terminal, set the actual demo ID and project folder below. This exercise uses the same isolated database as the browser. Do it after the main walkthrough.

```bash
cd ~/ai-knowledge-loss-prevention
source .venv/bin/activate
read -rp "Paste the demo ID: " demo_id
export EDI_SQLITE_PATH="$PWD/data/exam_demos/$demo_id/knowledge.sqlite3"
read -rsp "App demo password: " EDI_DEMO_PASSWORD; echo
export EDI_DEMO_PASSWORD
practice_dir=$(mktemp -d)
cp data/demo/later/handover_update.txt "$practice_dir/"
python -m backend.import_folder --project Atlas --watch --interval 15 --process "$practice_dir"
```

Watch the terminal report the scan, then check **Sources** for the processing job. Edit the copy in the practice folder and wait for the next scan. An unchanged file should not create another version. Browser and folder imports have separate source identities, so the practice copy can appear alongside the browser upload. Stop the watcher with **Ctrl+C** in its own terminal. The same importer supports a one-time import by omitting `--watch --interval 15 --process`. Without `--process`, start processing in Sources yourself.

### D. Explain the evaluation if an examiner asks “How accurate is it?”

The project includes labelled fictional cases for [extraction](data/evaluation/extraction.json) and [retrieval](data/evaluation/retrieval.json). The README records one run matching **12 of 12 claims** and **8 of 8 risk classifications**, and another ranking the expected source first for **5 of 5 questions** among three documents. Explain the denominators. These results describe a small exercise; they cannot establish accuracy on a company’s records. The [verification section](README.md#ff180-module-status) gives the commands to repeat the evaluations and live feature tests.

## If something on the screen looks different

| What you see | What to check next |
| --- | --- |
| Wrong project, empty dashboard or missing practice work | Select **Atlas** and check the demo ID. Starting another `new` creates a different workspace. |
| Login says to set the demo password | Set `EDI_DEMO_PASSWORD` in the terminal that starts the backend, then restart the same demo. Use the app password at sign-in. |
| A source is stored but search is empty | Read the indexing-stage result. Check Qdrant and the Ollama embedding model, then retry processing. |
| Graph unavailable or authentication failed | Check Docker Desktop, Neo4j, and the existing database’s password. Then use **Sync and load graph**. |
| The model picked the wrong person, role or environment | Open the original passage in **Expertise**. Correct or reject the claim and check the risk again. |
| Approval is blocked | Check for remaining `[NEEDS REVIEW]` markers, pending replacements and stale linked versions. Save edits before linking sources and submit the version before approving it. |
| Launch reports an occupied port | Use the terminal of the already-running project to stop it with **Ctrl+C** before starting the isolated demo. |

**Pause and resume:** Stop the launcher with **Ctrl+C** in its terminal. Next time, run `bash scripts/exam-demo.sh resume YOUR_DEMO_ID` from the project root. To rehearse from the original baseline, use `bash scripts/exam-demo.sh new` and save the new ID.
