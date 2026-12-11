import React, { useState } from 'react';

export type Evidence = { id: number; person: string; role: string; process: string; environment: string; filename: string; quote: string; chunk_id: string; version: number; review_state: string; review_revision: number; reviewer: string | null };
type Source = { id: number; filename: string; active_version: number; status: string };
type Chunk = { id: string; text: string; version: number };
type Event = { revision: number; action: string; actor: string; comment: string; created_at: string; before: Record<string, string> | null; after: Record<string, string> };
type Fields = { person: string; process: string; environment: string; role: string; quote: string };
type Props = { claims: Evidence[]; sources: Source[]; reviewer: boolean; root: string; busy: boolean; api: (path: string, options?: RequestInit) => Promise<any>; action: (fn: () => Promise<void>) => Promise<void>; onOpen: (c: Evidence) => void; onChanged: (graphUpdate?: string) => void };
const empty: Fields = { person:'', process:'', environment:'', role:'performed', quote:'' };

export default function ReviewPanel({claims,sources,reviewer,root,busy,api,action,onOpen,onChanged}:Props) {
  const [showRejected,setShowRejected] = useState(false);
  const [selected,setSelected] = useState<Evidence | null>(null);
  const [fields,setFields] = useState<Fields>(empty);
  const [comment,setComment] = useState('');
  const [history,setHistory] = useState<Event[] | null>(null);
  const [manual,setManual] = useState(false);
  const [sourceId,setSourceId] = useState('');
  const [chunks,setChunks] = useState<Chunk[]>([]);
  const [chunkId,setChunkId] = useState('');
  const shown = claims.filter(c => showRejected || c.review_state !== 'rejected');
  const set = (field:keyof Fields, value:string) => setFields(previous=>({...previous,[field]:value}));
  const pick = (claim:Evidence) => {setSelected(claim);setFields({person:claim.person,process:claim.process,environment:claim.environment,role:claim.role,quote:claim.quote});setComment('');setHistory(null);setManual(false);};
  const startManual = () => {setSelected(null);setFields(empty);setComment('');setHistory(null);setSourceId('');setChunks([]);setChunkId('');setManual(true);};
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
  return <section><div className="section-head"><div><p className="eyebrow">TRACEABLE RELATIONSHIPS</p><h2>Evidence by person</h2><p className="muted">Unreviewed model claims can affect risk counts. Review their roles and exact source quotes.</p></div>{reviewer && <button disabled={busy} onClick={startManual}>Add missing evidence</button>}</div><label className="checkbox-label"><input type="checkbox" checked={showRejected} onChange={e=>setShowRejected(e.target.checked)}/> Show rejected claims</label>{shown.length===0?<p className="empty">No evidence claims yet. Extract a source or add evidence from a passage.</p>:<div className="rows">{shown.map(c=><article className="claim" key={c.id}><div className="claim-top"><b>{c.person}</b><div><span className="pill">{c.role}</span> <span className="pill">{c.review_state}</span></div></div><p>{c.process} · {c.environment}</p><blockquote>“{c.quote}”</blockquote><button className="link" onClick={()=>onOpen(c)}>{c.filename} · version {c.version}</button>{reviewer && <button className="secondary" disabled={busy} onClick={()=>pick(c)}>Review or correct</button>}<button className="link" disabled={busy} onClick={()=>void action(async()=>{setSelected(c);setManual(false);setComment('');setFields({person:c.person,process:c.process,environment:c.environment,role:c.role,quote:c.quote});setHistory(await api(`${root}/claims/${c.id}/history`));})}>Review history</button></article>)}</div>}
  {(selected || manual) && <div className="runbook-editor review-editor"><div className="section-head"><div><p className="eyebrow">{manual?'MANUAL EVIDENCE':'EVIDENCE REVIEW'}</p><h2>{manual?'Add evidence from a source':`Review ${selected?.person}`}</h2></div><button className="secondary" onClick={()=>{setSelected(null);setManual(false);setHistory(null);}}>Close</button></div>{manual && <><label>Source document<select value={sourceId} onChange={e=>{setSourceId(e.target.value);setChunks([]);setChunkId('');}}><option value="">Choose a document</option>{sources.map(s=><option key={s.id} value={s.id}>{s.filename} · version {s.active_version}</option>)}</select></label><button className="secondary" disabled={!sourceId || busy} onClick={()=>void action(async()=>{const result:Chunk[]=await api(`${root}/sources/${sourceId}/chunks`);setChunks(result);setChunkId(result[0]?.id || '');})}>Load passages</button>{chunks.length>0 && <><label>Passage<select value={chunkId} onChange={e=>setChunkId(e.target.value)}>{chunks.map(c=><option key={c.id} value={c.id}>{c.id}</option>)}</select></label><blockquote className="passage-preview">{chunks.find(c=>c.id===chunkId)?.text}</blockquote></>}</>}{selected && <p className="muted">Source: {selected.filename} · version {selected.version} · passage {selected.chunk_id}. The quote must be copied exactly from this passage.</p>}
  {reviewer && <form onSubmit={e=>{e.preventDefault();void action(()=>save('accepted'));}}><div className="review-grid"><label>Person<input required value={fields.person} onChange={e=>set('person',e.target.value)}/></label><label>Process<input required value={fields.process} onChange={e=>set('process',e.target.value)}/></label><label>Environment<input required value={fields.environment} onChange={e=>set('environment',e.target.value)}/></label><label>Role<select value={fields.role} onChange={e=>set('role',e.target.value)}>{['performed','owns','observed','reviewed','documents'].map(r=><option key={r}>{r}</option>)}</select></label></div><label>Exact supporting quote<textarea rows={4} required value={fields.quote} onChange={e=>set('quote',e.target.value)}/></label><label>Review comment{!manual && ' (required for rejection)'}<input value={comment} onChange={e=>setComment(e.target.value)}/></label><div className="critical-form"><button disabled={busy}>{manual?'Add accepted evidence':'Accept and save'}</button>{!manual && <button type="button" className="secondary" disabled={busy} onClick={()=>void action(()=>save('rejected'))}>Reject evidence</button>}</div></form>}
  {selected && <button className="link" onClick={()=>void action(async()=>setHistory(await api(`${root}/claims/${selected.id}/history`)))}>Load review history</button>}{history && <div><h3>Review history</h3>{history.length===0?<p className="muted">No reviews yet.</p>:history.map(h=><div className="claim" key={h.revision}><p>{h.action} · {h.actor} · revision {h.revision} · {h.created_at}</p>{h.comment && <p>{h.comment}</p>}<details><summary>Show recorded changes</summary><pre>{JSON.stringify({before:h.before,after:h.after},null,2)}</pre></details></div>)}</div>}</div>}</section>;
}
