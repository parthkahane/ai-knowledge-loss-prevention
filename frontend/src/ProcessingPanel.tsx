import React, { useEffect, useRef, useState } from 'react';

type SourceResult = {filename:string; version:number; status:string; accepted?:number};
type Job = {id:string; status:string; stage:string; mode?:string; completed_sources:number; total_sources:number; requested_by:string; result:{sources?:SourceResult[]; index?:{indexed:number}|null; graph?:{claims:number}|null; errors?:string[]}};
type Props = {root:string; api:(path:string, options?:RequestInit)=>Promise<any>; onFinished:()=>void};

const stageLabels:Record<string,string> = {queued:'Queued', extracting:'Extracting evidence', indexing:'Indexing passages', syncing_graph:'Synchronizing graph', finished:'Finished', failed:'Failed', interrupted:'Interrupted'};
export default function ProcessingPanel({root,api,onFinished}:Props) {
  const [job,setJob] = useState<Job|null>(null);
  const [pendingFollowup,setPendingFollowup] = useState(false);
  const [starting,setStarting] = useState(false);
  const [error,setError] = useState('');
  const apiRef = useRef(api);
  const finishedRef = useRef(onFinished);
  const notified = useRef('');
  apiRef.current = api;
  finishedRef.current = onFinished;
  useEffect(()=>{
    let active = true;
    async function poll() {
      try {
        const data = await apiRef.current(`${root}/processing`);
        if (!active) return;
        setJob(data.job); setPendingFollowup(Boolean(data.pending_followup)); setError('');
        if (data.job && data.job.status!=='running') {
          const marker = `${data.job.id}:${data.job.status}`;
          if (notified.current!==marker) {notified.current=marker;finishedRef.current();}
        }
      } catch (e) { if (active) setError(e instanceof Error?e.message:String(e)); }
    }
    void poll(); const timer=window.setInterval(poll,3000);
    return ()=>{active=false;window.clearInterval(timer);};
  },[root]);
  async function start() {
    setStarting(true);setError('');
    try {const data=await apiRef.current(`${root}/processing`,{method:'POST'});setJob(data.job);}
    catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setStarting(false);}
  }
  const running=job?.status==='running';
  return <div className="processing-panel">
    <div className="section-head"><div><p className="eyebrow">PROCESSING</p><h3>Prepare project evidence</h3><p className="muted">Index passages, extract claims, and sync the graph. Replacements become active after indexing; previous reviews remain tied to their source versions.</p></div><button disabled={starting || running} onClick={()=>void start()}>{starting?'Starting…':running?'Processing…':job?'Run processing again':'Process all sources'}</button></div>
    {error && <p className="error" role="alert">{error}</p>}
    {pendingFollowup && <p className="notice" role="status">{running ? 'Recent changes are waiting for the current job to finish.' : 'An update is waiting to be processed. If it does not start, use the processing button.'}</p>}
    {job && <div aria-live="polite"><p><b>{stageLabels[job.stage] || job.stage}</b> · {job.status.replaceAll('_',' ')} {job.mode==='graph' && '· graph update only'} {job.stage==='extracting' && `· ${job.completed_sources}/${job.total_sources} sources`}</p>{job.status==='interrupted' && <p className="muted">The backend stopped before this job completed. Run processing again to retry.</p>}{job.status==='completed' && <p className="muted">{job.mode==='graph'?'Graph update finished.':'Processing finished; review model-extracted claims in Expertise for accuracy.'}</p>}{job.result.sources && job.result.sources.length>0 && <details><summary>Source results</summary>{job.result.sources.map((s,i)=><p className="muted" key={i}>{s.filename} · version {s.version} · {s.status.replaceAll('_',' ')}{s.accepted!==undefined?` · ${s.accepted} extracted`:''}</p>)}</details>}{job.result.index && <p className="muted">Search: {job.result.index.indexed} passages indexed.</p>}{job.result.graph && <p className="muted">Graph: {job.result.graph.claims} active claims synchronized.</p>}{job.result.errors && job.result.errors.length>0 && <div className="error"><b>Some steps need attention</b>{job.result.errors.map((message,i)=><p key={i}>{message}</p>)}</div>}</div>}
  </div>;
}
