import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import ReviewPanel, { type Evidence } from './ReviewPanel';
import ProcessingPanel from './ProcessingPanel';
import GraphExplorer from './GraphExplorer';
import ContextMentions, { type ContextMention } from './ContextMentions';
import Directory from './Directory';
import Overview, { prioritizeRisks, type Risk } from './Overview';
import RunbookSources, { type RunbookSource } from './RunbookSources';
import './style.css';

type Source = { id: number; filename: string; active_version: number; pending_version: number | null; status: string };
type Claim = Evidence;
type SearchHit = { chunk_id: string; text: string; version: number; filename: string; score: number };
type Citation = { chunk_id: string; filename: string; version: number; quote: string };
type Answer = { status: string; answer: string; citations: Citation[]; passages: SearchHit[]; retrieval_mode: string };
type Runbook = { id: number; process: string; environment: string; state: string; current_version: number; content: string; sources: RunbookSource[]; versions: {version:number;content:string;author:string;created_at:string}[]; history: {version:number;action:string;actor:string;comment:string;created_at:string}[] };

function App() {
  const [token, setToken] = useState('');
  const [username, setUsername] = useState('reviewer');
  const [password, setPassword] = useState('');
  const [projects, setProjects] = useState<Record<string, string>>({});
  const [isAdmin, setIsAdmin] = useState(false);
  const [project, setProject] = useState('');
  const [page, setPage] = useState('Overview');
  const [sources, setSources] = useState<Source[]>([]);
  const [claims, setClaims] = useState<Claim[]>([]);
  const [reviewClaims, setReviewClaims] = useState<Claim[]>([]);
  const [risks, setRisks] = useState<Risk[]>([]);
  const [error, setError] = useState('');
  const [uploadNotice, setUploadNotice] = useState('');
  const [graphNotice, setGraphNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [overviewState, setOverviewState] = useState<{project:string; status:'loading'|'ready'|'error'}>({project:'', status:'loading'});
  const [processingState, setProcessingState] = useState<'running'|'idle'|'unknown'|'error'>('unknown');
  const [passage, setPassage] = useState('');
  const [process, setProcess] = useState('');
  const [environment, setEnvironment] = useState('production');
  const [question, setQuestion] = useState('');
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [runbooks, setRunbooks] = useState<Runbook[]>([]);
  const [runbook, setRunbook] = useState<Runbook | null>(null);
  const [draftText, setDraftText] = useState('');
  const [reviewComment, setReviewComment] = useState('');
  const [graphClaims, setGraphClaims] = useState<Claim[] | null>(null);
  const [graphContexts, setGraphContexts] = useState<ContextMention[]>([]);
  const [rejectedContexts, setRejectedContexts] = useState<ContextMention[]>([]);
  const [contextPending, setContextPending] = useState(0);
  const [graphPending, setGraphPending] = useState(0);
  const [graphFilter, setGraphFilter] = useState('');
  const refreshId = useRef(0);

  async function api(path: string, options: RequestInit = {}) {
    const response = await fetch(path, { ...options, headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...options.headers } });
    const data = await response.json();
    if (response.status === 401 && token) { signOut(); setError('Your session ended. Please sign in again.'); throw new Error('Your session ended. Please sign in again.'); }
    if (!response.ok) throw new Error(data.detail || 'Request failed');
    return data;
  }
  async function refresh() {
    if (!token || !project) return;
    const requestId = ++refreshId.current;
    try {
      const root = `/api/projects/${encodeURIComponent(project)}`;
      const [s, c, all, r, d] = await Promise.all([api(`${root}/sources`), api(`${root}/claims`), api(`${root}/claims?include_rejected=true`), api(`${root}/risks`), api(`${root}/documentation`)]);
      if (requestId === refreshId.current) { setSources(s); setClaims(c); setReviewClaims(all); setRisks(r); setRunbooks(d); setError(''); setOverviewState({project,status:'ready'}); }
    } catch (e) { if (requestId === refreshId.current) { setError(String(e)); setOverviewState({project,status:'error'}); } }
  }
  useEffect(() => { refreshId.current++; setOverviewState({project,status:'loading'}); setProcessingState('unknown'); setSources([]); setClaims([]); setRisks([]); setHits(null); setAnswer(null); setQuestion(''); setPassage(''); setRunbook(null); setRunbooks([]); setDraftText(''); setReviewComment(''); setProcess(''); setEnvironment('production'); setReviewClaims([]); setGraphClaims(null); setGraphContexts([]); setRejectedContexts([]); setContextPending(0); setGraphPending(0); setGraphFilter(''); setUploadNotice(''); setGraphNotice(''); void refresh(); return () => { refreshId.current++; }; }, [token, project]);
  useEffect(() => {
    if (!token || !project) return;
    let active = true, inFlight = false, lastFinished = '';
    async function pollProcessing() {
      if (inFlight) return;
      inFlight = true;
      try {
        const membership = await api('/api/directory/me');
        if (!active) return;
        setProjects(membership.projects);
        if (!membership.projects[project]) {setProject(Object.keys(membership.projects)[0] || ''); return;}
        const data = await api(`/api/projects/${encodeURIComponent(project)}/processing`);
        if (!active) return;
        const job = data.job;
        setProcessingState(data.pending_followup || job?.status === 'running' ? 'running' :
          ['failed','interrupted','completed_with_errors'].includes(job?.status) ? 'error' : 'idle');
        if (job && job.status !== 'running') {
          const marker = `${job.id}:${job.status}`;
          if (lastFinished !== marker) { lastFinished = marker; void refresh(); }
        }
      } catch { if (active) setProcessingState('unknown'); }
      finally { inFlight = false; }
    }
    void pollProcessing();
    const timer = window.setInterval(pollProcessing, 5000);
    return () => { active = false; window.clearInterval(timer); };
  }, [token, project]);
  async function action(run: () => Promise<void>) {
    setBusy(true); setError('');
    try { await run(); await refresh(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }
  function signOut() {
    refreshId.current++;
    setToken(''); setPassword(''); setProjects({}); setIsAdmin(false); setProject(''); setPage('Overview');
    setQuestion(''); setHits(null); setAnswer(null); setPassage(''); setDraftText(''); setReviewComment('');
    setSources([]); setClaims([]); setReviewClaims([]); setRisks([]); setRunbook(null); setRunbooks([]);
    setGraphClaims(null); setGraphContexts([]); setRejectedContexts([]); setError('');
  }
  const root = `/api/projects/${encodeURIComponent(project)}`;
  function noteGraphUpdate(status?: string) {
    setGraphClaims(null); setGraphPending(0);
    setGraphNotice(status === 'needs_attention' ? 'The change was saved, but the graph update could not start. Open Graph and select Sync and load graph.' :
      status === 'manual' ? 'The change was saved. Open Graph and select Sync and load graph.' :
      status === 'queued' ? 'The change was saved and a graph update was requested. Check Sources for progress.' : '');
  }
  async function uploadFile(file: File) {
    setUploadNotice('');
    await action(async()=>{
      const form = new FormData(); form.append('file', file);
      const result = await api(root + '/sources', {method:'POST', body:form});
      if (result.processing === 'needs_attention') setUploadNotice('The file was saved, but automatic processing could not start. Select Run processing again.');
      else if (result.processing === 'manual') setUploadNotice('The file was saved. Select Process all sources.');
      else if (result.processing === 'unchanged') setUploadNotice('This file is unchanged; no new processing was needed.');
      else setUploadNotice('The file was saved and processing has been requested.');
    });
  }
  async function openEvidence(claim: Claim) {
    await action(async () => { const data = await api(`${root}/chunks/${encodeURIComponent(claim.chunk_id)}`); setPassage(`${data.filename} · version ${data.version}\n\n${data.text}`); });
  }
  async function openCitation(citation: Citation) {
    await action(async () => { const data = await api(`${root}/chunks/${encodeURIComponent(citation.chunk_id)}`); setPassage(`${data.filename} · version ${data.version}\n\n${data.text}`); });
  }
  async function openRunbookSource(chunkId:string) {
    await action(async()=>{const data=await api(`${root}/chunks/${encodeURIComponent(chunkId)}`);setPassage(`${data.filename} · version ${data.version}\n\n${data.text}`);});
  }
  async function loadRunbook(id:number) { const data = await api(`${root}/documentation/${id}`); setRunbook(data); setDraftText(data.content); }
  async function createRunbook(name:string, env:string) { await action(async()=>{const data=await api(`${root}/documentation`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({process:name,environment:env})}); await loadRunbook(data.id); setPage('Documentation');}); }
  async function loadGraph() { const [data, allContexts]=await Promise.all([api(`${root}/graph`), api(`${root}/context-mentions?include_rejected=true`)]); setGraphClaims(data.claims); setGraphPending(data.pending_count); setGraphContexts(data.context_mentions || []); setRejectedContexts(allContexts.filter((m:ContextMention)=>m.review_state==='rejected')); setContextPending(data.context_pending_count || 0); if (!data.pending_count && !data.context_pending_count) setGraphNotice(''); }
  if (!token) return <main className="login"><div className="login-card"><div className="logo">K</div><p className="eyebrow">KNOWLEDGE LENS</p><h1>Keep knowledge<br/>within reach.</h1><p className="muted">Sign in to your local project workspace.</p><form onSubmit={e => { e.preventDefault(); void action(async () => { const data = await api('/api/login', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({username,password}) }); setProjects(data.projects); setIsAdmin(Boolean(data.is_admin)); setProject(Object.keys(data.projects)[0] || ''); setToken(data.token); setPassword(''); }); }}><label>Username<input required autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} placeholder="Your username"/></label><label>Password<input type="password" autoComplete="current-password" required value={password} onChange={e=>setPassword(e.target.value)}/></label><button disabled={busy}>Sign in</button></form>{error && <p className="error">{error}</p>}<p className="small muted">Local demo accounts: reviewer, atlas, borealis. New employees use their own username and password.</p></div></main>;
  if (!project && !isAdmin) return <main className="login"><div className="login-card"><div className="logo">K</div><h1>No project access yet</h1><p className="muted">Ask the administrator to assign you to a project, then refresh your access.</p><div className="critical-form"><button disabled={busy} onClick={()=>void action(async()=>{const data=await api('/api/directory/me');setProjects(data.projects);setProject(Object.keys(data.projects)[0] || '');})}>Refresh access</button><button className="secondary" onClick={signOut}>Sign out</button></div>{error && <p className="error">{error}</p>}</div></main>;
  return <div className="shell"><aside><div className="brand"><span className="logo">K</span><span>Knowledge<br/><b>Lens</b></span></div><p className="nav-label">WORKSPACE</p><nav>{['Overview','Sources','Ask','Search','Expertise','Graph','Risks','Documentation',...(isAdmin?['Manage']:[])].map(n => <button key={n} className={page===n?'selected':''} onClick={()=>setPage(n)}>{n}</button>)}</nav><div className="sidebar-note"><b>Built on evidence</b><p>Review the original passage before acting on a finding.</p></div><button className="signout" disabled={busy} onClick={signOut}>Sign out</button></aside><main className="content"><header><div><p className="eyebrow">KNOWLEDGE CONTINUITY / {project.toUpperCase()}</p><h1>{page}</h1></div><label className="project-picker">Project<select value={project} disabled={busy} onChange={e=>setProject(e.target.value)}>{Object.keys(projects).map(p=><option key={p}>{p}</option>)}</select></label></header><div className="notice">Work in progress: verify model-extracted relationships, generated answers, and draft procedures against their sources.</div>{sources.some(s=>s.pending_version != null) && <div className="notice">Some source updates are waiting for indexing. Results and risks still use the previous versions; run processing to activate updates.</div>}{graphNotice && <div className="notice" role="status">{graphNotice}</div>}{error && <div className="error" role="alert">{error}</div>}{busy && <div className="loading">Working… model requests may take several minutes.</div>}
  {page==='Manage' && isAdmin && <Directory api={api} action={action} busy={busy} onProjectCreated={async name=>{const data=await api('/api/directory/me');setProjects(data.projects);setProject(name);}}/>}
  {page==='Overview' && <Overview project={project} state={overviewState.project === project ? overviewState.status : 'loading'} sources={sources} claims={claims} risks={risks} processing={processingState} onNavigate={setPage} onRetry={()=>void refresh()} riskList={<RiskList risks={prioritizeRisks(risks).slice(0,5)} onEvidence={openEvidence} onDraft={createRunbook}/>}/>}
  {page==='Sources' && <section><div className="section-head"><div><p className="eyebrow">EVIDENCE LIBRARY</p><h2>Source documents</h2><p className="muted">Upload a document, then prepare its evidence for the project.</p></div><label className="upload">Upload file<input type="file" accept=".txt,.md,.pdf,.docx,.eml" disabled={busy} onChange={e=>{const file=e.target.files?.[0]; if(file) void uploadFile(file); e.target.value='';}}/></label></div>{uploadNotice && <p className="notice" role="status">{uploadNotice}</p>}<ProcessingPanel key={project} root={root} api={api} onFinished={()=>{setGraphClaims(null);void refresh();}}/>{sources.length===0?<p className="empty">No sources yet. Upload a file to get started.</p>:<div className="rows">{sources.map(s=><div className="row" key={s.id}><div><b>{s.filename}</b><p className="muted">Active version {s.active_version}{s.pending_version != null && <> · Version {s.pending_version} waiting for indexing</>}</p></div><div className="row-actions"><button className="secondary" disabled={busy || s.pending_version != null} onClick={()=>void action(async()=>{await api(`${root}/sources/${s.id}/extract`,{method:'POST'});})}>Extract evidence</button><button className="secondary" disabled={busy || s.pending_version != null} onClick={()=>void action(async()=>{const result=await api(`${root}/sources/${s.id}/extract-context`,{method:'POST'});setUploadNotice(result.status==='already_extracted' ? 'Topics were already extracted for this version.' : `Found ${result.accepted} topic mentions. ${result.rejected.length ? 'Some mentions failed validation; review the source.' : ''}`);noteGraphUpdate(result.graph_update);})}>Find topics</button><button className="text-button" disabled={busy} onClick={()=>void action(async()=>{const result=await api(`${root}/sources/${s.id}`,{method:'DELETE'});noteGraphUpdate(result.graph_update);})}>Remove</button></div></div>)}</div>}</section>}
  {page==='Expertise' && <ReviewPanel key={project} claims={reviewClaims} sources={sources} reviewer={projects[project]==='reviewer'} root={root} busy={busy} api={api} action={action} onOpen={c=>void openEvidence(c)} onChanged={noteGraphUpdate}/>}
  {page==='Graph' && <section><div className="section-head"><div><p className="eyebrow">NEO4J KNOWLEDGE GRAPH</p><h2>People, processes and evidence</h2><p className="muted">Each card represents one source claim. Roles and environments are kept distinct.</p></div><div className="row-actions"><button className="secondary" disabled={busy} onClick={()=>void action(loadGraph)}>Load graph</button><button disabled={busy} onClick={()=>void action(async()=>{await api(`${root}/graph/sync`,{method:'POST'});await loadGraph();})}>Sync and load graph</button></div></div>{graphClaims===null?<p className="empty">Process sources, then select Load graph. Neo4j must be running.</p>:<>{graphPending>0 && <p className="notice">{graphPending} active claims are not yet in the graph. Sync again to include them.</p>}<label>Filter by process<select value={graphFilter} onChange={e=>setGraphFilter(e.target.value)}><option value="">All processes</option>{[...new Set(graphClaims.map(c=>c.process))].sort().map(p=><option key={p}>{p}</option>)}</select></label><GraphExplorer key={graphFilter} claims={graphClaims.filter(c=>!graphFilter || c.process===graphFilter)} onOpen={c=>void openEvidence(c)}/>{contextPending>0 && <p className="notice">{contextPending} topic mentions are waiting for graph synchronization.</p>}<ContextMentions mentions={graphContexts} rejected={rejectedContexts} reviewer={projects[project]==='reviewer'} busy={busy} onOpen={chunk=>void openRunbookSource(chunk)} onReview={(mention,decision,comment)=>void action(async()=>{const result=await api(`${root}/context-mentions/${mention.id}/review`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({decision,comment,expected_revision:mention.review_revision})});noteGraphUpdate(result.graph_update);})}/></>}</section>}
  {page==='Search' && <section><p className="eyebrow">SOURCE RETRIEVAL</p><h2>Find supporting passages</h2><p className="muted">Index active documents after uploads or edits. Results are raw passages, not generated answers.</p><div className="critical-form"><button disabled={busy} onClick={()=>void action(async()=>{await api(`${root}/index`,{method:'POST'});})}>Index active sources</button></div><form className="critical-form" onSubmit={e=>{e.preventDefault();setHits(null);void action(async()=>{const data=await api(`${root}/search`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({query:question,limit:5})});setHits(data.results);});}}><input required aria-label="Search question" placeholder="Ask about your sources" value={question} onChange={e=>setQuestion(e.target.value)}/><button disabled={busy}>Search</button></form>{hits && (hits.length===0?<p className="empty">No active passages found. Check that sources have been indexed.</p>:<div className="rows">{hits.map(hit=><article className="claim" key={hit.chunk_id}><b>{hit.filename} · version {hit.version}</b><blockquote>{hit.text}</blockquote><small className="muted">Passage {hit.chunk_id} · similarity {hit.score.toFixed(2)}</small></article>)}</div>)}</section>}
  {page==='Ask' && <section><p className="eyebrow">GROUNDED ASSISTANT</p><h2>Ask your project</h2><p className="muted">Answers are model-generated unless marked as source text. Verify each answer against its citations.</p><form className="critical-form" onSubmit={e=>{e.preventDefault();setAnswer(null);void action(async()=>{setAnswer(await api(`${root}/ask`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question})}));});}}><input required aria-label="Your question" placeholder="What do you need to know?" value={question} onChange={e=>setQuestion(e.target.value)}/><button disabled={busy}>Ask</button></form>{answer && <div className="rows"><article className="claim"><p className="eyebrow">{answer.status==='answered'?'MODEL-GENERATED ANSWER':answer.status==='extractive_command'?'SOURCE TEXT':answer.status.replaceAll('_',' ').toUpperCase()}</p><p>{answer.answer}</p>{answer.citations.map((c,i)=><div key={i}><blockquote>“{c.quote}”</blockquote><button className="link" onClick={()=>void openCitation(c)}>{c.filename} · version {c.version}</button></div>)}</article><p className="muted">{answer.retrieval_mode==='keyword_fallback'?'Keyword fallback (semantic retrieval unavailable)':'Semantic retrieval'} · Supporting passages</p>{answer.passages.map(h=><article className="claim" key={h.chunk_id}><b>{h.filename} · version {h.version}</b><blockquote>{h.text}</blockquote></article>)}</div>}</section>}
  {page==='Risks' && <section><p className="eyebrow">COVERAGE</p><h2>Critical process coverage</h2><p className="muted">Only evidenced performers count; observers and reviewers remain visible as evidence.</p>{projects[project]==='reviewer' && <form className="critical-form" onSubmit={e=>{e.preventDefault();void action(async()=>{await api(`${root}/critical-processes`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({process,environment})});setProcess('');});}}><input placeholder="Process name" required value={process} onChange={e=>setProcess(e.target.value)}/><input placeholder="Environment" required value={environment} onChange={e=>setEnvironment(e.target.value)}/><button disabled={busy}>Mark critical</button></form>}<RiskList risks={risks} onEvidence={openEvidence} onDraft={createRunbook}/></section>}
  {page==='Documentation' && <section><div className="section-head"><div><p className="eyebrow">REVIEW WORKFLOW</p><h2>Runbooks</h2><p className="muted">Drafts are not approved reference material. Verify procedures and sources before approval.</p></div></div><form className="critical-form" onSubmit={e=>{e.preventDefault();void createRunbook(process,environment);}}><input required placeholder="Process name" value={process} onChange={e=>setProcess(e.target.value)}/><input required placeholder="Environment" value={environment} onChange={e=>setEnvironment(e.target.value)}/><button disabled={busy}>Create draft</button></form>{runbooks.length===0?<p className="empty">No runbooks yet. Create a draft or start from a risk.</p>:<div className="rows">{runbooks.map(d=><div className="row" key={d.id}><div><b>{d.process}</b><p className="muted">{d.environment} · version {d.current_version} · {d.state}</p></div><button className="secondary" disabled={busy} onClick={()=>void action(()=>loadRunbook(d.id))}>Open</button></div>)}</div>}{runbook && <div className="runbook-editor"><div className="section-head"><div><h2>{runbook.process} · {runbook.environment}</h2><p className="muted">Version {runbook.current_version} · {runbook.state}</p></div><button className="secondary" onClick={()=>setRunbook(null)}>Close</button></div><label>Runbook content<textarea value={draftText} readOnly={!['draft','rejected'].includes(runbook.state)} onChange={e=>setDraftText(e.target.value)} rows={18}/></label><RunbookSources key={runbook.id} runbook={runbook} sources={sources} root={root} busy={busy} draftChanged={draftText!==runbook.content} api={api} action={action} onReload={()=>loadRunbook(runbook.id)} onOpen={chunk=>void openRunbookSource(chunk)}/><div className="critical-form">{['draft','rejected'].includes(runbook.state) && <button disabled={busy} onClick={()=>void action(async()=>{await api(`${root}/documentation/${runbook.id}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({content:draftText,expected_version:runbook.current_version})});await loadRunbook(runbook.id);})}>Save new version</button>}{runbook.state==='draft' && <button className="secondary" disabled={busy || draftText!==runbook.content} onClick={()=>void action(async()=>{await api(`${root}/documentation/${runbook.id}/submit`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_version:runbook.current_version})});await loadRunbook(runbook.id);})}>Submit for review</button>}</div>{runbook.state==='submitted' && projects[project]==='reviewer' && <div><label>Review comment (required for rejection)<input value={reviewComment} onChange={e=>setReviewComment(e.target.value)}/></label><div className="critical-form">{['approve','reject'].map(a=><button className={a==='reject'?'secondary':''} key={a} disabled={busy} onClick={()=>void action(async()=>{await api(`${root}/documentation/${runbook.id}/${a}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_version:runbook.current_version,comment:reviewComment})});setReviewComment('');await loadRunbook(runbook.id);})}>{a==='approve'?'Approve':'Reject'}</button>)}</div></div>}<h3>Review history</h3><div className="rows">{runbook.history.map((h,i)=><p className="muted" key={i}>{h.action} · version {h.version} · {h.actor} · {h.created_at}{h.comment?` · ${h.comment}`:''}</p>)}</div><details><summary>Previous versions</summary>{runbook.versions.map(v=><details key={v.version}><summary>Version {v.version} · {v.author}</summary><pre>{v.content}</pre></details>)}</details></div>}</section>}
  {passage && <div className="overlay" onClick={()=>setPassage('')}><div className="modal" role="dialog" aria-modal="true" onClick={e=>e.stopPropagation()}><div className="section-head"><h2>Source passage</h2><button className="secondary" onClick={()=>setPassage('')}>Close</button></div><pre>{passage}</pre></div></div>}</main></div>;
}
function RiskList({risks,onEvidence,onDraft}:{risks:Risk[];onEvidence:(claim:Claim)=>void;onDraft:(process:string,environment:string)=>void}) { return risks.length===0?<p className="empty">No critical processes have been marked yet.</p>:<div className="rows">{risks.map(r=><article className="risk" key={`${r.process}:${r.environment}`}><div className="claim-top"><div><h3>{r.process}</h3><p className="muted">{r.environment} · {r.practitioner_count} evidenced practitioner{r.practitioner_count===1?'':'s'}</p></div><span className="pill">{r.coverage.replaceAll('_',' ')}</span></div><p>{r.follow_up}</p>{r.unreviewed_evidence_count>0 && <p className="muted">{r.unreviewed_evidence_count} evidence claim(s) need human review.</p>}<p>Documentation: <b>{r.documentation_status==='approved'?'Approved runbook':'No approved runbook'}</b></p>{r.documentation_status!=='approved' && <button className="secondary" onClick={()=>onDraft(r.process,r.environment)}>Create runbook draft</button>}{r.evidence.map(c=><p key={c.id} className="evidence"><b>{c.person}</b> {c.role} · {c.review_state} · <button className="link" onClick={()=>onEvidence(c)}>{c.filename}</button></p>)}</article>)}</div>; }
createRoot(document.getElementById('root')!).render(<App/>);
