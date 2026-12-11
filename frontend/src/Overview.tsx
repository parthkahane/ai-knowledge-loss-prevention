import React from 'react';
import { type Evidence } from './ReviewPanel';

export type Risk = { badge_id?: number; process: string; environment: string; coverage: string; practitioner_count: number; unreviewed_evidence_count: number; documentation_status: string; evidence: Evidence[]; follow_up: string };
type Source = { pending_version: number | null };
type Props = {
  reviewer: boolean;
  state: 'loading' | 'ready' | 'error';
  sources: Source[];
  claims: Evidence[];
  risks: Risk[];
  riskList: React.ReactNode;
  onNavigate: (page: string) => void;
  onRetry: () => void;
  processing: 'running' | 'idle' | 'unknown' | 'error';
};

export function prioritizeRisks(risks: Risk[]) {
  const order: Record<string, number> = {single_practitioner: 0, unknown: 1, multiple_practitioners: 2};
  return [...risks].sort((a, b) =>
    (order[a.coverage] ?? 3) - (order[b.coverage] ?? 3) ||
    Number(a.documentation_status === 'approved') - Number(b.documentation_status === 'approved') ||
    b.unreviewed_evidence_count - a.unreviewed_evidence_count ||
    a.process.localeCompare(b.process) || a.environment.localeCompare(b.environment));
}

function CountBar({items}: {items: {label: string; count: number; color: string}[]}) {
  return <><div className="coverage-bar" aria-hidden="true">{items.filter(item => item.count > 0).map(item => <span key={item.label} className={item.color} style={{flexGrow:item.count}}/>)}</div>
    <ul className="coverage-legend">{items.map(item=><li key={item.label}><span><i className={item.color}/>{item.label}</span><strong>{item.count}</strong></li>)}</ul></>;
}

export default function Overview({reviewer, state, sources, claims, risks, riskList, onNavigate, onRetry, processing}: Props) {
  if (state === 'loading') return <section><p className="muted" role="status">Loading project information…</p></section>;
  if (state === 'error') return <section><p className="error" role="alert">The overview could not be loaded. Check the backend and try again.</p><button className="secondary overview-retry" onClick={onRetry}>Retry</button></section>;

  const total = risks.length;
  const single = risks.filter(r => r.coverage === 'single_practitioner').length;
  const unknown = risks.filter(r => r.coverage === 'unknown').length;
  const multiple = risks.filter(r => r.coverage === 'multiple_practitioners').length;
  const otherCoverage = total - single - unknown - multiple;
  const approved = risks.filter(r => r.documentation_status === 'approved').length;
  const needsDocs = risks.filter(r => r.documentation_status === 'missing_approved_runbook').length;
  const otherDocs = total - approved - needsDocs;
  const unreviewed = claims.filter(c => c.review_state === 'unreviewed').length;
  const pending = sources.filter(s => s.pending_version != null).length;
  return <>
    <div className="metrics">
      <div><span>Project documents</span><strong>{sources.length}</strong><small>Current files available in Sources.</small></div>
      <div><span>Statements about people’s work</span><strong>{claims.length}</strong><small>Each statement links a person to a task mentioned in a document.</small></div>
      <div><span>Tasks with only one recorded performer</span><strong>{total ? single : '—'}</strong><small>{total ? 'Counts only the important tasks your team chose to track.' : 'Choose a task to start measuring this.'}</small></div>
    </div>
    {processing === 'running' && <p className="overview-progress" role="status">A document update is running or waiting to start. These numbers will refresh when it finishes.</p>}
    {processing === 'unknown' && <p className="overview-progress" role="status">Update status is unavailable. <button className="link" onClick={()=>onNavigate('Sources')}>Check document updates</button></p>}
    {processing === 'error' && <p className="overview-progress" role="status">The last update had a problem. Some results may be incomplete. <button className="link" onClick={()=>onNavigate('Sources')}>See what went wrong</button></p>}

    <section className="coverage-section">
      <div className="section-head"><div><h2>Who can cover important tasks?</h2>
        <p className="muted">{total ? 'Each task is tracked separately for where it was done. For example, restoring a live database and restoring a test database count separately.' : 'No tasks are being tracked yet. A reviewer can choose work the team needs to keep running when someone is away.'}</p></div></div>
      {total === 0 ? <div className="empty"><p>{reviewer ? 'In Risks, enter a task such as “database restore” and where it happens, such as “production” for the live system. Choose “Mark critical” to track it.' : 'Ask a project reviewer to mark an important task in Risks, such as restoring the live database.'}</p>
        <button className="secondary overview-empty-action" onClick={()=>onNavigate('Risks')}>{reviewer ? 'Choose a task in Risks' : 'View Risks'}</button></div> :
        <div className="coverage-grid">
          <div className="coverage-card"><h3>Who has done the work?</h3><p className="muted">Each person counts once per task, even if several documents mention them. Only people recorded as doing the work count.</p>
            <CountBar items={[{label:'Tasks with one recorded performer',count:single,color:'coverage-single'},{label:'Tasks with no recorded performer',count:unknown,color:'coverage-unknown'},{label:'Tasks with two or more performers',count:multiple,color:'coverage-multiple'},...(otherCoverage?[{label:'Count unavailable',count:otherCoverage,color:'coverage-other'}]:[])]}/>
            {unknown > 0 && <small>Someone may know how to do the work even if the documents do not say who.</small>}</div>
          <div className="coverage-card"><h3>Are there instructions to follow?</h3><p className="muted">A runbook is a written guide for a task. A reviewer checks and approves it.</p>
            <CountBar items={[{label:'Tasks needing an approved guide',count:needsDocs,color:'coverage-needs-docs'},{label:'Tasks with an approved guide',count:approved,color:'coverage-approved'},...(otherDocs?[{label:'Guide status unavailable',count:otherDocs,color:'coverage-other'}]:[])]}/></div>
        </div>}
    </section>

    <section><div className="section-head"><h2>What needs checking?</h2></div><div className="overview-actions">
      <div><strong>{unreviewed ? `${unreviewed} work ${unreviewed === 1 ? 'statement needs' : 'statements need'} review` : 'No statements waiting for review'}</strong>
        <p className="muted">{unreviewed ? 'The AI can mix up who did a task and who watched. Compare each statement with the original words.' : 'You can open a statement to see the document it came from.'}</p>
        <button className="link" onClick={()=>onNavigate('Expertise')}>{reviewer && unreviewed ? 'Check statements in Expertise' : 'View statements in Expertise'}</button></div>
      <div><strong>{pending ? `${pending} updated ${pending === 1 ? 'file is' : 'files are'} waiting` : 'No updated files waiting'}</strong>
        <p className="muted">When a file is replaced, the old version stays in use until the new one is ready for search.</p>
        <button className="link" onClick={()=>onNavigate('Sources')}>{sources.length ? 'View documents in Sources' : 'Add your first document'}</button></div>
    </div></section>

    {total > 0 && <section><div className="section-head"><div><h2>Tasks to check first</h2><p className="muted">Showing {Math.min(total, 5)} of {total}. Tasks with one recorded performer appear first. Open a document below to check who did the work.</p></div><button className="secondary" onClick={()=>onNavigate('Risks')}>View all tracked tasks</button></div>{riskList}</section>}
  </>;
}
