import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import ReviewPanel, { type Evidence } from './ReviewPanel';
import ProcessingPanel from './ProcessingPanel';
import GraphExplorer from './GraphExplorer';
import ContextMentions, { type ContextMention } from './ContextMentions';
import Directory from './Directory';
import Overview, { prioritizeRisks, type Risk } from './Overview';
import RunbookSources, { type RunbookSource } from './RunbookSources';
import RiskBadge from './RiskBadge';
import ProjectMembers from './ProjectMembers';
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
  const [displayName, setDisplayName] = useState('');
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
  const [searchedQuestion, setSearchedQuestion] = useState('');
  const [indexNotice, setIndexNotice] = useState('');
  const [answeredQuestion, setAnsweredQuestion] = useState('');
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
  useEffect(() => { refreshId.current++; setOverviewState({project,status:'loading'}); setProcessingState('unknown'); setSources([]); setClaims([]); setRisks([]); setHits(null); setSearchedQuestion(''); setIndexNotice(''); setAnswer(null); setQuestion(''); setPassage(''); setRunbook(null); setRunbooks([]); setDraftText(''); setReviewComment(''); setProcess(''); setEnvironment('production'); setReviewClaims([]); setGraphClaims(null); setGraphContexts([]); setRejectedContexts([]); setContextPending(0); setGraphPending(0); setGraphFilter(''); setUploadNotice(''); setGraphNotice(''); void refresh(); return () => { refreshId.current++; }; }, [token, project]);
  useEffect(() => {
    if (!token || !project) return;
    let active = true, inFlight = false, lastFinished = '';
    async function pollProcessing() {
      if (inFlight) return;
      inFlight = true;
      try {
        const membership = await api('/api/directory/me');
        if (!active) return;
        setProjects(membership.projects); setDisplayName(membership.full_name || membership.username);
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
    setToken(''); setPassword(''); setDisplayName(''); setProjects({}); setIsAdmin(false); setProject(''); setPage('Overview');
    setQuestion(''); setAnsweredQuestion(''); setSearchedQuestion(''); setIndexNotice(''); setHits(null); setAnswer(null); setPassage(''); setDraftText(''); setReviewComment('');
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
  if (!token) return <main className="login"><div className="login-card"><div className="logo">K</div><p className="eyebrow">KNOWLEDGE LENS</p><h1>Keep knowledge<br/>within reach.</h1><p className="muted">Sign in to your local project workspace.</p><form onSubmit={e => { e.preventDefault(); void action(async () => { const data = await api('/api/login', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({username,password}) }); setDisplayName(data.full_name || username.trim()); setProjects(data.projects); setIsAdmin(Boolean(data.is_admin)); setProject(Object.keys(data.projects)[0] || ''); setToken(data.token); setPassword(''); }); }}><label>Username<input required autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} placeholder="Your username"/></label><label>Password<input type="password" autoComplete="current-password" required value={password} onChange={e=>setPassword(e.target.value)}/></label><button disabled={busy}>Sign in</button></form>{error && <p className="error">{error}</p>}<p className="small muted">Local demo accounts: reviewer, atlas, borealis. New employees use their own username and password.</p></div></main>;
  if (!project && !isAdmin) return <main className="login"><div className="login-card"><div className="logo">K</div><h1>No project access yet</h1><p className="muted">Ask the administrator to assign you to a project, then refresh your access.</p><div className="critical-form"><button disabled={busy} onClick={()=>void action(async()=>{const data=await api('/api/directory/me');setProjects(data.projects);setProject(Object.keys(data.projects)[0] || '');})}>Refresh access</button><button className="secondary" onClick={signOut}>Sign out</button></div>{error && <p className="error">{error}</p>}</div></main>;
  return <div className="shell"><aside><div className="brand"><span className="logo">K</span><span>Knowledge<br/><b>Lens</b></span></div><p className="nav-label">WORKSPACE</p><nav>{['Overview','Sources','Ask','Search','Expertise','Graph','Risks','Documentation',...(isAdmin?['Manage']:[])].map(n => <button key={n} className={page===n?'selected':''} onClick={()=>setPage(n)}>{n}</button>)}</nav><div className="account-panel" aria-label="Signed-in account"><span className="account-caption">Signed in as</span><strong className="account-name">{displayName}</strong><span className="account-role">{isAdmin ? 'Administrator' : projects[project] === 'reviewer' ? 'Reviewer' : projects[project] === 'member' ? 'Member' : 'No project role'}</span>{isAdmin && projects[project] === 'reviewer' && <span className="account-project-role">Reviewer in {project}</span>}<button className="signout" disabled={busy} onClick={signOut}>Log out</button></div></aside><main className="content"><header><div><p className="eyebrow">KNOWLEDGE CONTINUITY / {project.toUpperCase()}</p><h1>{page}</h1></div><div className="project-header-controls"><label className="project-picker">Project<select value={project} disabled={busy} onChange={e=>setProject(e.target.value)}>{Object.keys(projects).map(p=><option key={p}>{p}</option>)}</select></label>{page==='Overview' && project && <ProjectMembers key={project} project={project} api={api}/>}</div></header>{page!=='Overview' && <div className="notice">Work in progress: verify model-extracted relationships, generated answers, and draft procedures against their sources.</div>}{page!=='Overview' && sources.some(s=>s.pending_version != null) && <div className="notice">Some source updates are waiting for indexing. Results and risks still use the previous versions; run processing to activate updates.</div>}{graphNotice && <div className="notice" role="status">{graphNotice}</div>}{['Overview','Risks','Expertise'].includes(page) && risks.some(r=>!Number.isSafeInteger(r.badge_id) || !r.badge_id || r.badge_id < 1) && <div className="notice" role="status">Risk codes are unavailable because the backend needs updating. Restart the app in its terminal, then sign in again.</div>}{error && <div className="error" role="alert">{error}</div>}{busy && <div className="loading">Working… model requests may take several minutes.</div>}
  {page==='Manage' && isAdmin && <Directory api={api} action={action} busy={busy} onProjectCreated={async name=>{const data=await api('/api/directory/me');setProjects(data.projects);setProject(name);}}/>}
  {page==='Overview' && <Overview reviewer={projects[project]==='reviewer'} state={overviewState.project === project ? overviewState.status : 'loading'} sources={sources} claims={claims} risks={risks} processing={processingState} onNavigate={setPage} onRetry={()=>void refresh()} riskList={<RiskList risks={prioritizeRisks(risks).slice(0,5)} onEvidence={openEvidence} onDraft={createRunbook} onGuides={()=>setPage('Documentation')}/>}/>}
  {page==='Sources' && <section><div className="section-head"><div><h2>Project documents</h2><p className="muted">Add files your team can search and learn from.</p></div><label className="upload">+ Add document<input type="file" accept=".txt,.md,.pdf,.docx,.eml" disabled={busy} onChange={e=>{const file=e.target.files?.[0]; if(file) void uploadFile(file); e.target.value='';}}/></label></div>{uploadNotice && <p className="notice" role="status">{uploadNotice}</p>}<ProcessingPanel key={project} root={root} api={api} onFinished={()=>{setGraphClaims(null);void refresh();}}/><div className="source-list-heading"><h3>Documents</h3><span>{sources.length} {sources.length===1?'file':'files'}</span></div>{sources.length===0?<p className="empty">No documents yet. Choose Add document to get started.</p>:<div className="rows">{sources.map(s=><div className="row source-row" key={s.id}><div className="source-info"><b>{s.filename}</b><p className="muted">{s.active_version != null ? `Current version ${s.active_version}` : 'Preparing first version'}{s.pending_version != null && <> · Version {s.pending_version} waiting for search preparation</>}</p></div><details className="source-actions"><summary>Document actions</summary><div className="row-actions"><button className="secondary" disabled={busy || s.pending_version != null} onClick={()=>void action(async()=>{await api(`${root}/sources/${s.id}/extract`,{method:'POST'});})}>Extract evidence</button><button className="secondary" disabled={busy || s.pending_version != null} onClick={()=>void action(async()=>{const result=await api(`${root}/sources/${s.id}/extract-context`,{method:'POST'});setUploadNotice(result.status==='already_extracted' ? 'Topics were already extracted for this version.' : `Found ${result.accepted} topic mentions. ${result.rejected.length ? 'Some mentions failed validation; review the source.' : ''}`);noteGraphUpdate(result.graph_update);})}>Find topics</button><button className="text-button" disabled={busy} onClick={()=>void action(async()=>{const result=await api(`${root}/sources/${s.id}`,{method:'DELETE'});noteGraphUpdate(result.graph_update);})}>Remove</button></div></details></div>)}</div>}</section>}
  {page==='Expertise' && <ReviewPanel key={project} risks={risks} claims={reviewClaims} sources={sources} reviewer={projects[project]==='reviewer'} root={root} busy={busy} api={api} action={action} onOpen={c=>void openEvidence(c)} onChanged={noteGraphUpdate}/>}
  {page==='Graph' && <section><div className="section-head"><div><p className="eyebrow">NEO4J KNOWLEDGE GRAPH</p><h2>People, processes and evidence</h2><p className="muted">Each card represents one source claim. Roles and environments are kept distinct.</p></div><div className="row-actions"><button className="secondary" disabled={busy} onClick={()=>void action(loadGraph)}>Load graph</button><button disabled={busy} onClick={()=>void action(async()=>{await api(`${root}/graph/sync`,{method:'POST'});await loadGraph();})}>Sync and load graph</button></div></div>{graphClaims===null?<p className="empty">Process sources, then select Load graph. Neo4j must be running.</p>:<>{graphPending>0 && <p className="notice">{graphPending} active claims are not yet in the graph. Sync again to include them.</p>}<label>Filter by process<select value={graphFilter} onChange={e=>setGraphFilter(e.target.value)}><option value="">All processes</option>{[...new Set(graphClaims.map(c=>c.process))].sort().map(p=><option key={p}>{p}</option>)}</select></label><GraphExplorer key={graphFilter} claims={graphClaims.filter(c=>!graphFilter || c.process===graphFilter)} onOpen={c=>void openEvidence(c)}/>{contextPending>0 && <p className="notice">{contextPending} topic mentions are waiting for graph synchronization.</p>}<ContextMentions mentions={graphContexts} rejected={rejectedContexts} reviewer={projects[project]==='reviewer'} busy={busy} onOpen={chunk=>void openRunbookSource(chunk)} onReview={(mention,decision,comment)=>void action(async()=>{const result=await api(`${root}/context-mentions/${mention.id}/review`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({decision,comment,expected_revision:mention.review_revision})});noteGraphUpdate(result.graph_update);})}/></>}</section>}
  {page==='Search' && <section className="search-page">
    <h2>Search project documents</h2>
    <p className="muted">Find passages related to your question or topic.</p>
    <form className="ask-form search-form" onSubmit={e=>{
      e.preventDefault();
      const query = question.trim();
      if (!query) return;
      setHits(null);
      setSearchedQuestion('');
      void action(async()=>{
        const data = await api(`${root}/search`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({query,limit:5})});
        setSearchedQuestion(query);
        setHits(data.results);
      });
    }}>
      <label htmlFor="search-query">What are you looking for?</label>
      <textarea id="search-query" required rows={Math.max(2, question.split('\n').reduce((lines, part)=>lines + Math.max(1, Math.ceil(part.length / 65)), 0))} placeholder="For example, who restored the production database?" value={question} onChange={e=>setQuestion(e.target.value)}/>
      <button disabled={busy}>Search documents</button>
    </form>
    <details className="search-preparation">
      <summary>Having trouble finding a document?</summary>
      <p>Documents are usually prepared automatically after upload. If a document is missing from results, prepare the current documents for search again.</p>
      <button className="secondary" disabled={busy} onClick={()=>{setIndexNotice('');void action(async()=>{await api(`${root}/index`,{method:'POST'});setIndexNotice('Documents are ready for search. Try your search again.');});}}>Prepare documents for search</button>
      {indexNotice && <p role="status">{indexNotice}</p>}
    </details>
    {hits && <div className="search-results" aria-live="polite">
      <div className="search-results-heading"><div><h3>Search results</h3><p className="muted">{hits.length} {hits.length===1?'passage':'passages'} found</p></div></div>
      <div className="ask-submitted-question"><span>Your search</span><p>{searchedQuestion}</p></div>
      {hits.length===0 ? <p className="empty">No matching passages found. Try different words or prepare your documents for search.</p> :
        <div className="ask-passage-list">{hits.map((hit,index)=><details className="ask-passage search-result" key={hit.chunk_id} open={index===0}><summary><span>{hit.filename}</span><small>Version {hit.version} · View passage</small></summary><blockquote>{hit.text}</blockquote><p className="search-result-meta">Passage {hit.chunk_id} · Similarity {hit.score.toFixed(2)}</p></details>)}</div>}
    </div>}
  </section>}
  {page==='Ask' && <section className="ask-page">
    <h2>Ask your project</h2>
    <p className="muted">Ask a question about your documents, then check the cited source.</p>
    <form className="ask-form" onSubmit={e=>{
      e.preventDefault();
      const submittedQuestion = question.trim();
      if (!submittedQuestion) return;
      setAnswer(null);
      setAnsweredQuestion('');
      void action(async()=>{
        const result = await api(`${root}/ask`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:submittedQuestion})});
        setAnsweredQuestion(submittedQuestion);
        setAnswer(result);
      });
    }}>
      <label htmlFor="ask-question">Your question</label>
      <textarea id="ask-question" required rows={Math.max(2, question.split('\n').reduce((lines, part)=>lines + Math.max(1, Math.ceil(part.length / 65)), 0))} placeholder="What would you like to know?" value={question} onChange={e=>setQuestion(e.target.value)}/>
      <button disabled={busy}>Ask</button>
    </form>
    {answer && <div className="ask-results">
      <div className="ask-submitted-question"><span>Your question</span><p>{answeredQuestion}</p></div>
      <article className="ask-answer">
        <h3>{answer.status==='answered'?'Model-generated answer':answer.status==='extractive_command'?'Answer from source text':answer.status.replaceAll('_',' ')}</h3>
        <p className="ask-answer-text">{answer.answer}</p>
        {answer.citations.length > 0 && <div className="ask-citations"><h4>Cited {answer.citations.length===1?'source':'sources'}</h4>{answer.citations.map((c,i)=><div className="ask-citation" key={i}><blockquote>“{c.quote}”</blockquote><button className="link" onClick={()=>void openCitation(c)}>{c.filename} · version {c.version}</button></div>)}</div>}
      </article>
      <div className="ask-passages-heading"><h3>{answer.retrieval_mode==='keyword_fallback'?'Keyword search':'Semantic retrieval'} · Supporting passages</h3><p className="muted">{answer.retrieval_mode==='keyword_fallback'?'Semantic search is unavailable. These passages were found by keyword.':'These related passages were found in your project documents.'} Check each one for relevance.</p></div>
      {answer.passages.length===0 ? <p className="empty">No supporting passages found.</p> : <div className="ask-passage-list">{answer.passages.map(h=><details className="ask-passage" key={h.chunk_id}><summary><span>{h.filename}</span><small>Version {h.version} · View passage</small></summary><blockquote>{h.text}</blockquote></details>)}</div>}
    </div>}
  </section>}
  {page==='Risks' && <section className="risks-page">
    <h2>Important tasks</h2>
    <p className="muted risks-intro">Track who has done essential work and whether the team has an approved guide.</p>
    {projects[project]==='reviewer' && <details className="risk-add">
      <summary>+ Track an important task</summary>
      <p className="muted">Use the task name and environment recorded in your documents. For example, database restore in production.</p>
      <form className="risk-form" onSubmit={e=>{e.preventDefault();void action(async()=>{await api(`${root}/critical-processes`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({process,environment})});setProcess('');});}}>
        <label>Task name<input placeholder="e.g. database restore" required value={process} onChange={e=>setProcess(e.target.value)}/></label>
        <label>Environment<input placeholder="e.g. production" required value={environment} onChange={e=>setEnvironment(e.target.value)}/></label>
        <button disabled={busy}>Start tracking</button>
      </form>
    </details>}
    <div className="risk-list-heading"><h3>Tracked tasks</h3><span>{risks.length} {risks.length===1?'task':'tasks'}</span></div>
    <RiskList risks={risks} onEvidence={openEvidence} onDraft={createRunbook} onGuides={()=>setPage('Documentation')}/>
  </section>}
  {page==='Documentation' && <section className="documentation-page"><div className="section-head"><div><h2>Team guides</h2><p className="muted">Create, review and approve instructions for important tasks.</p></div></div><details className="risk-add"><summary>+ Create a guide</summary><p className="muted">Choose the task and where it is performed. A new guide starts as a draft.</p><form className="critical-form" onSubmit={e=>{e.preventDefault();void createRunbook(process,environment);}}><input required placeholder="Process name" value={process} onChange={e=>setProcess(e.target.value)}/><input required placeholder="Environment" value={environment} onChange={e=>setEnvironment(e.target.value)}/><button disabled={busy}>Create draft</button></form></details><div className="risk-list-heading"><h3>Guides</h3><span>{runbooks.length} {runbooks.length===1?'guide':'guides'}</span></div>{runbooks.length===0?<p className="empty">No runbooks yet. Create a draft or start from a risk.</p>:<div className="rows">{runbooks.map(d=><div className="row guide-row" key={d.id}><div><b>{d.process}</b><p className="muted">{d.environment} · version {d.current_version} · Guide #{d.id}</p></div><div className="guide-actions"><span className={`guide-status ${d.state}`}>{d.state==='submitted'?'In review':d.state==='approved'?'Approved':d.state==='rejected'?'Needs changes':'Draft'}</span><button className="secondary" disabled={busy} onClick={()=>void action(()=>loadRunbook(d.id))}>Open</button>{projects[project]==='reviewer' && <button className="guide-delete" disabled={busy} onClick={()=>{if(!window.confirm(`Delete guide #${d.id} for ${d.process} in ${d.environment}? ${d.state==='approved'?'This may reopen its documentation gap. ':''}The guide will be removed from the list.`))return;void action(async()=>{await api(`${root}/documentation/${d.id}?expected_version=${d.current_version}&expected_state=${encodeURIComponent(d.state)}`,{method:'DELETE'});if(runbook?.id===d.id){setRunbook(null);setDraftText('');}});}}>Delete</button>}</div></div>)}</div>}{runbook && <div className="runbook-editor"><div className="section-head"><div><h2>{runbook.process} · {runbook.environment}</h2><p className="muted">Version {runbook.current_version} · {runbook.state}</p></div><button className="secondary" onClick={()=>setRunbook(null)}>Close</button></div><label>Runbook content<textarea value={draftText} readOnly={!['draft','rejected'].includes(runbook.state)} onChange={e=>setDraftText(e.target.value)} rows={18}/></label><RunbookSources key={runbook.id} runbook={runbook} sources={sources} root={root} busy={busy} draftChanged={draftText!==runbook.content} api={api} action={action} onReload={()=>loadRunbook(runbook.id)} onOpen={chunk=>void openRunbookSource(chunk)}/><div className="critical-form">{['draft','rejected'].includes(runbook.state) && <button disabled={busy} onClick={()=>void action(async()=>{await api(`${root}/documentation/${runbook.id}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({content:draftText,expected_version:runbook.current_version})});await loadRunbook(runbook.id);})}>Save new version</button>}{runbook.state==='draft' && <button className="secondary" disabled={busy || draftText!==runbook.content} onClick={()=>void action(async()=>{await api(`${root}/documentation/${runbook.id}/submit`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_version:runbook.current_version})});await loadRunbook(runbook.id);})}>Submit for review</button>}</div>{runbook.state==='submitted' && projects[project]==='reviewer' && <div><label>Review comment (required for rejection)<input value={reviewComment} onChange={e=>setReviewComment(e.target.value)}/></label><div className="critical-form">{['approve','reject'].map(a=><button className={a==='reject'?'secondary':''} key={a} disabled={busy} onClick={()=>void action(async()=>{await api(`${root}/documentation/${runbook.id}/${a}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_version:runbook.current_version,comment:reviewComment})});setReviewComment('');await loadRunbook(runbook.id);})}>{a==='approve'?'Approve':'Reject'}</button>)}</div></div>}<h3>Review history</h3><div className="rows">{runbook.history.map((h,i)=><p className="muted" key={i}>{h.action} · version {h.version} · {h.actor} · {h.created_at}{h.comment?` · ${h.comment}`:''}</p>)}</div><details><summary>Previous versions</summary>{runbook.versions.map(v=><details key={v.version}><summary>Version {v.version} · {v.author}</summary><pre>{v.content}</pre></details>)}</details></div>}</section>}
  {passage && <div className="overlay" onClick={()=>setPassage('')}><div className="modal" role="dialog" aria-modal="true" onClick={e=>e.stopPropagation()}><div className="section-head"><h2>Source passage</h2><button className="secondary" onClick={()=>setPassage('')}>Close</button></div><pre>{passage}</pre></div></div>}</main></div>;
}
function RiskList({risks,onEvidence,onDraft,onGuides}:{risks:Risk[];onEvidence:(claim:Claim)=>void;onDraft:(process:string,environment:string)=>void;onGuides:()=>void}) {
  if (!risks.length) return <p className="empty">No important tasks are being tracked yet. A reviewer can add one in Risks.</p>;
  return <div className="risk-card-grid">{risks.map(r=>{
    const status = r.coverage==='single_practitioner' ? 'One person recorded' : r.coverage==='unknown' ? 'Performer unknown' : r.coverage==='multiple_practitioners' ? 'Multiple people recorded' : 'Status unavailable';
    const guidance = r.coverage==='unknown' ? 'Check the documents or ask the team who has done this task.' : r.coverage==='single_practitioner' ? 'Consider a handover so another person can learn this task.' : r.coverage==='multiple_practitioners' ? 'Keep the evidence and guide up to date.' : 'Check this task in Risks for more information.';
    return <details className="risk-tile" key={`${r.process}:${r.environment}`}>
      <summary>
        <div className="risk-tile-title"><RiskBadge id={r.badge_id}/><h3>{r.process}</h3></div>
        <dl className="risk-tile-facts">
          <div><dt>Environment</dt><dd>{r.environment}</dd></div>
          <div><dt>People recorded as performing</dt><dd>{r.practitioner_count}</dd></div>
          <div><dt>Written guide</dt><dd>{r.documentation_status==='approved'?'Approved':r.documentation_status==='missing_approved_runbook'?'Needs approval':'Status unavailable'}</dd></div>
        </dl>
        <span className={`risk-status ${r.coverage}`}>{status}</span>
        <span className="risk-tile-toggle"><span className="risk-open-label">View details</span><span className="risk-close-label">Hide details</span><span aria-hidden="true">⌄</span></span>
      </summary>
      <div className="risk-tile-details">
        <p>{guidance}</p>
        {r.coverage==='unknown' && <p className="muted">No matching performer was found in the current documents.</p>}
        {r.unreviewed_evidence_count>0 && <p className="risk-review-note">{r.unreviewed_evidence_count} {r.unreviewed_evidence_count===1?'statement needs':'statements need'} review in Expertise. The count may change after review.</p>}
        {r.documentation_status==='missing_approved_runbook' ? <button className="secondary risk-draft" onClick={()=>onDraft(r.process,r.environment)}>Create a guide draft</button> : r.documentation_status==='approved' && <button className="secondary risk-draft" onClick={onGuides}>View guides</button>}
        <div className="risk-evidence"><h4>Supporting statements <span>{r.evidence.length}</span></h4><p className="muted">Only people recorded as performing this task count. Observers and reviewers are shown for context.</p>
          {r.evidence.length===0 ? <p className="muted">No matching statements found.</p> : r.evidence.map(c=><div key={c.id} className="risk-evidence-row"><div><strong>{c.person}</strong><span>{c.role} · {c.review_state==='unreviewed'?'needs review':c.review_state}</span></div><button className="link" onClick={()=>onEvidence(c)}>{c.filename}</button></div>)}
        </div>
      </div>
    </details>;
  })}</div>;
}createRoot(document.getElementById('root')!).render(<App/>);
