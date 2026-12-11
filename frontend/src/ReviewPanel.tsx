import React, { useRef, useState } from 'react';
import RiskBadge from './RiskBadge';
import { type Risk } from './Overview';

export type Evidence = { id: number; person: string; role: string; process: string; environment: string; filename: string; quote: string; chunk_id: string; version: number; review_state: string; review_revision: number; reviewer: string | null };
type Source = { id: number; filename: string; active_version: number; status: string };
type Chunk = { id: string; text: string; version: number };
type Event = { revision: number; action: string; actor: string; comment: string; created_at: string; before: Record<string, string> | null; after: Record<string, string> };
type Fields = { person: string; process: string; environment: string; role: string; quote: string };
type Props = { risks: Risk[]; claims: Evidence[]; sources: Source[]; reviewer: boolean; root: string; busy: boolean; api: (path: string, options?: RequestInit) => Promise<any>; action: (fn: () => Promise<void>) => Promise<void>; onOpen: (c: Evidence) => void; onChanged: (graphUpdate?: string) => void };
const empty: Fields = { person:'', process:'', environment:'', role:'performed', quote:'' };

export default function ReviewPanel({risks,claims,sources,reviewer,root,busy,api,action,onOpen,onChanged}:Props) {
  const [showRejected,setShowRejected] = useState(false);
  const [personFilter,setPersonFilter] = useState('');
  const [statusFilter,setStatusFilter] = useState('all');
  const [selected,setSelected] = useState<Evidence | null>(null);
  const [fields,setFields] = useState<Fields>(empty);
  const [comment,setComment] = useState('');
  const [history,setHistory] = useState<Event[] | null>(null);
  const [manual,setManual] = useState(false);
  const [sourceId,setSourceId] = useState('');
  const [chunks,setChunks] = useState<Chunk[]>([]);
  const [chunkId,setChunkId] = useState('');
  const people = [...new Set(claims.map(c => c.person))].sort((a,b)=>a.localeCompare(b));
  const shown = claims.filter(c => (showRejected || c.review_state !== 'rejected') &&
    (!personFilter || c.person === personFilter) &&
    (statusFilter === 'all' || c.review_state === statusFilter));
  const set = (field:keyof Fields, value:string) => setFields(previous=>({...previous,[field]:value}));
  const [historyId, setHistoryId] = useState<number | null>(null);
  const [historyError, setHistoryError] = useState('');
  const [saveError, setSaveError] = useState('');
  const historyRequest = useRef(0);
  function closeHistory() {
    historyRequest.current++;
    setHistoryId(null);
    setHistory(null);
    setHistoryError('');
  }
  async function openHistory(claim: Evidence) {
    const request = ++historyRequest.current;
    setSelected(null);
    setManual(false);
    setHistoryId(claim.id);
    setHistory(null);
    setHistoryError('');
    try {
      const events = await api(`${root}/claims/${claim.id}/history`);
      if (request === historyRequest.current) setHistory(events);
    } catch (error) {
      if (request === historyRequest.current)
        setHistoryError(error instanceof Error ? error.message : 'Could not load history.');
    }
  }
  function submitReview(decision: 'accepted' | 'rejected') {
    setSaveError('');
    void action(async () => {
      try { await save(decision); }
      catch (error) {
        setSaveError(error instanceof Error ? error.message : 'Could not save review.');
        throw error;
      }
    });
  }
  const pick = (claim:Evidence) => {closeHistory();setSaveError('');setSelected(claim);setFields({person:claim.person,process:claim.process,environment:claim.environment,role:claim.role,quote:claim.quote});setComment('');setHistory(null);setManual(false);};
  const startManual = () => {closeHistory();setSaveError('');setSelected(null);setFields(empty);setComment('');setHistory(null);setSourceId('');setChunks([]);setChunkId('');setManual(true);};
  async function save(decision:'accepted'|'rejected') {
    if (decision==='rejected' && !comment.trim()) throw new Error('Please enter a reason for rejecting this evidence.');
    let result: {graph_update?: string} | undefined;
    if (manual) {
      if (!chunkId) throw new Error('Select an active passage first.');
      result = await api(`${root}/claims/manual`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...fields,chunk_id:chunkId,comment})});
    } else if (selected) {
      result = await api(`${root}/claims/${selected.id}/review`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({...fields,decision,expected_revision:selected.review_revision,comment})});
    }
    setSelected(null);setManual(false);setHistory(null);onChanged(result?.graph_update);
  }
  const editor = <div className="runbook-editor review-editor"><div className="section-head"><div><p className="eyebrow">{manual?'MANUAL EVIDENCE':'EVIDENCE REVIEW'}</p><h2>{manual?'Add evidence from a source':`Review ${selected?.person}`}</h2></div><button className="secondary" onClick={()=>{setSelected(null);setManual(false);setHistory(null);}}>Close</button></div>{manual && <><label>Source document<select value={sourceId} onChange={e=>{setSourceId(e.target.value);setChunks([]);setChunkId('');}}><option value="">Choose a document</option>{sources.map(s=><option key={s.id} value={s.id}>{s.filename} · version {s.active_version}</option>)}</select></label><button className="secondary" disabled={!sourceId || busy} onClick={()=>void action(async()=>{const result:Chunk[]=await api(`${root}/sources/${sourceId}/chunks`);setChunks(result);setChunkId(result[0]?.id || '');})}>Load passages</button>{chunks.length>0 && <><label>Passage<select value={chunkId} onChange={e=>setChunkId(e.target.value)}>{chunks.map(c=><option key={c.id} value={c.id}>{c.id}</option>)}</select></label><blockquote className="passage-preview">{chunks.find(c=>c.id===chunkId)?.text}</blockquote></>}</>}{selected && <p className="muted">Source: {selected.filename} · version {selected.version} · passage {selected.chunk_id}. The quote must be copied exactly from this passage.</p>}
  {saveError && <p role="alert">{saveError}</p>}{reviewer && <form onSubmit={e=>{e.preventDefault();submitReview('accepted');}}><div className="review-grid"><label>Person<input required value={fields.person} onChange={e=>set('person',e.target.value)}/></label><label>Process<input required value={fields.process} onChange={e=>set('process',e.target.value)}/></label><label>Environment<input required value={fields.environment} onChange={e=>set('environment',e.target.value)}/></label><label>Role<select value={fields.role} onChange={e=>set('role',e.target.value)}>{['performed','owns','observed','reviewed','documents'].map(r=><option key={r}>{r}</option>)}</select></label></div><label>Exact supporting quote<textarea rows={4} required value={fields.quote} onChange={e=>set('quote',e.target.value)}/></label><label>Review comment{!manual && ' (required for rejection)'}<input value={comment} onChange={e=>setComment(e.target.value)}/></label><div className="critical-form"><button disabled={busy}>{manual?'Add accepted evidence':'Accept and save'}</button>{!manual && <button type="button" className="secondary" disabled={busy} onClick={()=>submitReview('rejected')}>Reject evidence</button>}</div></form>}
  </div>;
  return <section className="expertise-page"><div className="section-head"><div><h2>People and their work</h2><p className="muted">See what project documents say each person did. Check the original words before accepting a statement.</p></div>{reviewer && <button disabled={busy} onClick={startManual}>+ Add a statement</button>}</div>{manual && editor}<div className="expertise-filters">
    <label>Person<select value={personFilter} onChange={e=>setPersonFilter(e.target.value)}><option value="">All people</option>{people.map(person=><option key={person} value={person}>{person}</option>)}</select></label>
    <label>Review status<select value={statusFilter} onChange={e=>setStatusFilter(e.target.value)}><option value="all">All statuses</option><option value="unreviewed">Needs review</option><option value="accepted">Accepted</option>{showRejected && <option value="rejected">Rejected</option>}</select></label>
    <label className="checkbox-label"><input type="checkbox" checked={showRejected} onChange={e=>{setShowRejected(e.target.checked);if(!e.target.checked && statusFilter==='rejected')setStatusFilter('all');}}/> Include rejected</label>
  </div>
  <p className="expertise-count" aria-live="polite">{shown.length} {shown.length===1?'statement':'statements'}</p>
  {shown.length===0?<p className="empty">{claims.length===0?'No statements yet. Add a document in Sources to get started.':'No statements match these filters.'}</p>:<div className="rows">{shown.map(c=><article className="claim expertise-card" key={c.id}>
    <div className="expertise-card-head"><div><h3>{c.person}</h3><p className="expertise-task">{c.process} <span>in {c.environment}</span></p></div><span className={`expertise-status ${c.review_state==='unreviewed'?'needs-review':''}`}>{c.review_state==='unreviewed'?'Needs review':c.review_state==='accepted'?'Accepted':c.review_state==='rejected'?'Rejected':c.review_state}</span></div>
    <div className="expertise-risk">{risks.filter(r=>r.evidence.some(e=>e.id===c.id) || (r.process.trim().replace(/\s+/g,' ').toLocaleLowerCase()===c.process.trim().replace(/\s+/g,' ').toLocaleLowerCase() && r.environment.trim().replace(/\s+/g,' ').toLocaleLowerCase()===c.environment.trim().replace(/\s+/g,' ').toLocaleLowerCase())).map(r=><RiskBadge key={r.badge_id} id={r.badge_id}/>)}</div>
    <p className="expertise-role"><strong>Person’s role</strong> {c.role}</p>
    <p className="expertise-quote-label">Words from the document</p>
    <blockquote>“{c.quote}”</blockquote>
    <div className="expertise-actions"><button className="link" onClick={()=>onOpen(c)}>{c.filename} · version {c.version}</button>{reviewer && <button className="secondary" disabled={busy} aria-expanded={selected?.id === c.id} onClick={()=>pick(c)}>Review or correct</button>}<button className="link" disabled={busy} aria-expanded={historyId === c.id} onClick={()=>void openHistory(c)}>Review history</button></div>
        {selected?.id === c.id && editor}
        {historyId === c.id && <div className="runbook-editor">
          <div className="section-head"><h3>Review history for {c.person}</h3><button className="secondary" onClick={closeHistory}>Close</button></div>
          {historyError ? <p role="alert">{historyError} <button className="link" onClick={()=>void openHistory(c)}>Retry</button></p> :
            history === null ? <p role="status">Loading review history…</p> :
            history.length === 0 ? <p>No reviews yet.</p> : history.map(h=><div className="claim" key={h.revision}><p>{h.action} · {h.actor} · revision {h.revision} · {h.created_at}</p>{h.comment && <p>{h.comment}</p>}<details><summary>Show recorded changes</summary><pre>{JSON.stringify({before:h.before,after:h.after},null,2)}</pre></details></div>) }
        </div>}
      </article>)}</div>}
    </section>;
}
