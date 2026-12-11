import React, { useState } from 'react';

export type ContextMention = { id:number; category:string; name:string; quote:string; filename:string; version:number; chunk_id:string; review_state:string; review_revision:number };
type Props = { mentions:ContextMention[]; rejected:ContextMention[]; reviewer:boolean; busy:boolean; onOpen:(chunk:string)=>void; onReview:(mention:ContextMention, decision:string, comment:string)=>void };

export default function ContextMentions({mentions, rejected, reviewer, busy, onOpen, onReview}:Props) {
  const [comments, setComments] = useState<Record<number,string>>({});
  const [showRejected, setShowRejected] = useState(false);
  const visible = showRejected ? [...mentions, ...rejected] : mentions;
  return <div className="runbook-editor"><h2>Projects, departments, technologies and decisions</h2>
    <p className="muted">These are mentions in source documents. They do not automatically establish who belongs to a department or uses a technology. Review each quote.</p>
    {reviewer && rejected.length > 0 && <button className="secondary" onClick={()=>setShowRejected(!showRejected)}>{showRejected ? 'Hide rejected mentions' : 'Show rejected mentions'}</button>}
    {visible.length === 0 ? <p className="empty">No topic mentions in the graph yet. Process new sources or use Find topics on an existing source, then sync the graph.</p> : <div className="rows">{visible.map(m => <article className="claim" key={m.id}>
      <p className="eyebrow">{m.category.toUpperCase()} · {m.review_state.toUpperCase()}</p><h3>{m.name}</h3><blockquote>“{m.quote}”</blockquote>
      <button className="link" onClick={()=>onOpen(m.chunk_id)}>{m.filename} · version {m.version}</button>
      {reviewer && <div><label>Review comment (required to reject)<input value={comments[m.id] || ''} onChange={e=>setComments({...comments,[m.id]:e.target.value})}/></label><div className="row-actions">
        <button className="secondary" disabled={busy || m.review_state==='accepted'} onClick={()=>onReview(m,'accepted',comments[m.id] || '')}>Accept mention</button>
        <button className="secondary" disabled={busy || m.review_state==='rejected' || !comments[m.id]?.trim()} onClick={()=>onReview(m,'rejected',comments[m.id] || '')}>Reject mention</button>
      </div></div>}
    </article>)}</div>}
  </div>;
}
