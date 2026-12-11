import React from 'react';
import { type Evidence } from './ReviewPanel';

export type Risk = { process: string; environment: string; coverage: string; practitioner_count: number; unreviewed_evidence_count: number; documentation_status: string; evidence: Evidence[]; follow_up: string };
type Source = { pending_version: number | null };
type Props = {
  project: string;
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

export default function Overview({project, state, sources, claims, risks, riskList, onNavigate, onRetry, processing}: Props) {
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
    <div className="intro"><div><p className="eyebrow">YOUR KNOWLEDGE AT A GLANCE</p><h2>Make expertise visible.</h2><p>See which critical processes need more evidence or an approved runbook.</p></div><span className="intro-mark" aria-hidden="true">✳</span></div>
    {processing === 'running' && <p className="overview-progress" role="status">Processing is running or queued. These numbers will refresh when it finishes.</p>}
    {processing === 'unknown' && <p className="overview-progress" role="status">Processing status is unavailable. Check Sources for details.</p>}
    {processing === 'error' && <p className="overview-progress" role="status">The latest processing job needs attention. Open Sources for the error and retry options. <button className="link" onClick={()=>onNavigate('Sources')}>Open sources</button></p>}
    <div className="metrics"><div><span>Active sources</span><strong>{sources.length}</strong><small>Documents in {project}</small></div><div><span>Evidence claims</span><strong>{claims.length}</strong><small>From active versions</small></div><div><span>Single-practitioner findings</span><strong>{single}</strong><small>Critical process and environment pairs</small></div></div>
    <section className="coverage-section"><div className="section-head"><div><p className="eyebrow">KNOWLEDGE COVERAGE</p><h2>Where to focus</h2><p className="muted">Counts are for the {total} critical process and environment pair{total === 1 ? '' : 's'} in {project}.</p></div><button className="secondary" onClick={()=>onNavigate('Risks')}>View risks</button></div>
      {total === 0 ? <div className="empty"><p>No critical processes have been marked yet. A reviewer can mark one in Risks to start tracking its coverage.</p><button className="secondary overview-empty-action" onClick={()=>onNavigate('Risks')}>Open risks</button></div> : <div className="coverage-grid">
        <div className="coverage-card"><h3>Practitioner evidence</h3><p className="muted">Only people evidenced as performing the process count.</p><CountBar items={[{label:'One evidenced practitioner',count:single,color:'coverage-single'},{label:'No practitioner evidence',count:unknown,color:'coverage-unknown'},{label:'Two or more evidenced',count:multiple,color:'coverage-multiple'},...(otherCoverage?[{label:'Status unavailable',count:otherCoverage,color:'coverage-other'}]:[])]}/></div>
        <div className="coverage-card"><h3>Runbook status</h3><p className="muted">Documentation is assessed separately from practitioner evidence.</p><CountBar items={[{label:'Needs an approved runbook',count:needsDocs,color:'coverage-needs-docs'},{label:'Approved runbook',count:approved,color:'coverage-approved'},...(otherDocs?[{label:'Status unavailable',count:otherDocs,color:'coverage-other'}]:[])]}/></div>
      </div>}
      <p className="coverage-note">No practitioner evidence means coverage is unknown. Unreviewed model claims may affect these counts; check the source before relying on a finding.</p>
    </section>
    <section><div className="section-head"><div><p className="eyebrow">NEXT STEPS</p><h2>Keep evidence current</h2></div></div><div className="overview-actions">
      <div><strong>{unreviewed} unreviewed claim{unreviewed === 1 ? '' : 's'}</strong><p className="muted">Check the person, role, process and environment against the source.</p><button className="link" onClick={()=>onNavigate('Expertise')}>Review evidence</button></div>
      <div><strong>{pending} replacement{pending === 1 ? '' : 's'} waiting for indexing</strong><p className="muted">Previous versions remain active while replacements are pending.</p><button className="link" onClick={()=>onNavigate('Sources')}>Open sources</button></div>
    </div></section>
    <section><div className="section-head"><div><p className="eyebrow">PRIORITY</p><h2>Critical processes</h2><p className="muted">Showing up to five: single-practitioner findings first, then unknown and multiple-practitioner coverage.</p></div><button className="secondary" onClick={()=>onNavigate('Risks')}>View all risks</button></div>{riskList}</section>
  </>;
}
