import React, { useState } from 'react';

export type RunbookSource = {source_id:number; version:number; filename:string|null; status:string; first_chunk_id:string|null};
type Source = {id:number; filename:string; active_version:number; pending_version:number|null};
type Props = {
  runbook:{id:number; state:string; current_version:number; sources:RunbookSource[]};
  sources:Source[]; root:string; busy:boolean; draftChanged:boolean;
  api:(path:string, options?:RequestInit)=>Promise<any>;
  action:(fn:()=>Promise<void>)=>Promise<void>;
  onReload:()=>Promise<void>; onOpen:(chunkId:string)=>void;
};

export default function RunbookSources({runbook,sources,root,busy,draftChanged,api,action,onReload,onOpen}:Props) {
  const [selected,setSelected] = useState('');
  const editable = ['draft','rejected'].includes(runbook.state);
  const available = sources.filter(s=>s.pending_version == null && !runbook.sources.some(link=>link.source_id===s.id));
  const labels:Record<string,string> = {active:'current', pending_replacement:'replacement waiting for indexing', replaced:'source changed', removed:'source removed'};
  return <div className="runbook-sources"><h3>Linked sources</h3><p className="muted">Link every source used in the procedure. Source links help detect later changes; they do not verify the procedure itself.</p>
    {runbook.sources.length===0 ? <p className="muted">No sources linked yet.</p> : <ul>{runbook.sources.map(source=><li key={`${source.source_id}:${source.version}`}>
      {source.first_chunk_id && ['active','pending_replacement'].includes(source.status) ? <button className="link" onClick={()=>onOpen(source.first_chunk_id!)}>{source.filename || 'Source'} · version {source.version}</button> : <span>{source.filename || 'Source'} · version {source.version}</span>}
      <span className="muted"> · {labels[source.status] || source.status}</span>
    </li>)}</ul>}
    {editable && <><div className="runbook-source-form"><label>Link another source<select value={selected} onChange={e=>setSelected(e.target.value)}><option value="">Choose a source</option>{available.map(source=><option key={source.id} value={source.id}>{source.filename} · version {source.active_version}</option>)}</select></label><button className="secondary" disabled={!selected || busy || draftChanged} onClick={()=>void action(async()=>{await api(`${root}/documentation/${runbook.id}/sources`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({source_id:Number(selected),expected_version:runbook.current_version})});setSelected('');await onReload();})}>Link source</button></div>{draftChanged && <p className="muted">Save your edits before linking a source.</p>}</>}
  </div>;
}
