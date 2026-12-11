import React, { useEffect, useRef, useState } from 'react';

type SourceResult = {filename:string; version:number; status:string; accepted?:number};
type Job = {id:string; status:string; stage:string; mode?:string; completed_sources:number; total_sources:number; requested_by:string; result:{sources?:SourceResult[]; index?:{indexed:number}|null; graph?:{claims:number}|null; errors?:string[]}};
type Props = {root:string; api:(path:string, options?:RequestInit)=>Promise<any>; onFinished:()=>void};

const stageLabels:Record<string,string> = {queued:'Waiting to start', extracting:'Finding statements about work', indexing:'Preparing documents for search', syncing_graph:'Updating the graph', finished:'Update finished', failed:'Update failed', interrupted:'Update interrupted'};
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
    <div className="section-head"><div><h3>Document preparation</h3><p className="muted">Uploaded files are prepared for search, people’s work, and the graph. This can take a few minutes.</p></div><button className="secondary" disabled={starting || running} onClick={()=>void start()}>{starting?'Starting…':running?'Preparing…':job?'Prepare again':'Prepare documents'}</button></div>
    {error && <p className="error" role="alert">{error}</p>}
    {pendingFollowup && <p className="notice" role="status">{running ? 'Recent changes are waiting for the current job to finish.' : 'An update is waiting to be processed. If it does not start, use the processing button.'}</p>}
    {!job && !error && <p className="muted">No preparation has run yet. Upload a file or choose Prepare documents.</p>}
    {job && <div aria-live="polite"><p><b>{job.status === 'completed_with_errors' ? 'Some steps need attention' : stageLabels[job.stage] || job.stage}</b>{job.mode==='graph' && ' · graph update'} {job.stage==='extracting' && `· ${job.completed_sources}/${job.total_sources} documents`}</p>{job.status==='interrupted' && <p className="muted">The app stopped before this update finished. Choose Prepare again.</p>}{job.status==='completed' && <p className="muted">{job.mode==='graph'?'The graph has been updated.':'Documents are ready. Check the AI’s statements in Expertise.'}</p>}{job.result.errors && job.result.errors.length>0 && <div className="error"><b>Check these items</b>{job.result.errors.map((message,i)=><p key={i}>{message}</p>)}</div>}{(job.result.sources?.length || job.result.index || job.result.graph) && <details className="processing-details"><summary>View update details</summary>{job.result.sources?.map((s,i)=><p className="muted" key={i}>{s.filename} · version {s.version} · {s.status.replaceAll('_',' ')}{s.accepted!==undefined?` · ${s.accepted} statements found`:''}</p>)}{job.result.index && <p className="muted">Search: {job.result.index.indexed} passages prepared.</p>}{job.result.graph && <p className="muted">Graph: {job.result.graph.claims} statements updated.</p>}</details>}</div>}
  </div>;
}
