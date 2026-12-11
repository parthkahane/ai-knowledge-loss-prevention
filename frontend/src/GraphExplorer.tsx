import React, { useMemo, useState } from 'react';
import { type Evidence } from './ReviewPanel';

type Props = { claims: Evidence[]; onOpen: (claim: Evidence) => void };
type Selection = { kind: 'person' | 'process'; key: string };
type Person = { key: string; name: string };
type Process = { key: string; name: string; environment: string };

const LIMIT = 30;
const normalize = (value: string) => value.trim().replace(/\s+/g, ' ').toLocaleLowerCase();
const personKey = (claim: Evidence) => normalize(claim.person);
const processKey = (claim: Evidence) => JSON.stringify([normalize(claim.process), normalize(claim.environment)]);
const shorter = (text: string, length = 28) => text.length > length ? text.slice(0, length - 1) + '…' : text;

export default function GraphExplorer({claims, onOpen}: Props) {
  const [selection, setSelection] = useState<Selection | null>(null);
  const {people, processes, edges} = useMemo(() => {
    const personMap = new Map<string, Person>();
    const processMap = new Map<string, Process>();
    const edgeMap = new Map<string, {person: string; process: string}>();
    for (const claim of claims) {
      const person = personKey(claim), process = processKey(claim);
      if (!personMap.has(person)) personMap.set(person, {key: person, name: claim.person});
      if (!processMap.has(process)) processMap.set(process, {key: process, name: claim.process, environment: claim.environment});
      edgeMap.set(JSON.stringify([person, process]), {person, process});
    }
    return {
      people: [...personMap.values()].sort((a,b) => a.name.localeCompare(b.name)),
      processes: [...processMap.values()].sort((a,b) => a.name.localeCompare(b.name) || a.environment.localeCompare(b.environment)),
      edges: [...edgeMap.values()],
    };
  }, [claims]);
  const visiblePeople = people.slice(0, LIMIT);
  const visibleProcesses = processes.slice(0, LIMIT);
  const personPositions = new Map(visiblePeople.map((person, index) => [person.key, 64 + index * 68]));
  const processPositions = new Map(visibleProcesses.map((process, index) => [process.key, 64 + index * 68]));
  const height = Math.max(170, 80 + Math.max(visiblePeople.length, visibleProcesses.length) * 68);
  const selectedClaims = selection ? claims.filter(c => selection.kind === 'person' ? personKey(c) === selection.key : processKey(c) === selection.key) : claims;
  const activeSelection = selectedClaims.length ? selection : null;
  const shown = activeSelection ? selectedClaims : claims;
  const selectedProcess = activeSelection?.kind === 'process' ? processes.find(p => p.key === activeSelection.key) : undefined;
  const label = activeSelection?.kind === 'person' ? people.find(p => p.key === activeSelection.key)?.name :
    selectedProcess ? `${selectedProcess.name} · ${selectedProcess.environment}` : undefined;
  function select(next: Selection) {
    setSelection(current => current?.kind === next.kind && current.key === next.key ? null : next);
  }
  function onKey(event: React.KeyboardEvent<SVGGElement>, next: Selection) {
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); select(next); }
  }
  if (!claims.length) return <p className="empty">No graph evidence for this selection. Extract and sync source evidence first.</p>;
  return <div className="graph-explorer">
    <div className="graph-summary"><div><h3>Explore the connections</h3><p className="muted">Select a person or process to see its supporting claims below. A line groups connections; roles are shown in the evidence.</p></div><button className="secondary" disabled={!activeSelection} onClick={()=>setSelection(null)}>Show all evidence</button></div>
    <div className="graph-legend"><span><i className="legend-person"/> Person</span><span><i className="legend-process"/> Process and environment</span><span>{claims.length} evidence claim{claims.length === 1 ? '' : 's'}</span></div>
    <div className="graph-canvas" tabIndex={0} aria-label="Scrollable knowledge graph">
      <svg viewBox={`0 0 900 ${height}`} width="900" height={height} role="group" aria-label="People connected to processes by evidence">
        <text className="graph-column-label" x="36" y="28">PEOPLE</text>
        <text className="graph-column-label" x="612" y="28">PROCESSES AND ENVIRONMENTS</text>
        {edges.map(edge => {
          const y1 = personPositions.get(edge.person), y2 = processPositions.get(edge.process);
          if (y1 === undefined || y2 === undefined) return null;
          const highlighted = !activeSelection || (activeSelection.kind === 'person' ? activeSelection.key === edge.person : activeSelection.key === edge.process);
          return <path key={JSON.stringify([edge.person,edge.process])} className={highlighted ? 'graph-edge' : 'graph-edge dimmed'} d={`M 278 ${y1} C 410 ${y1}, 490 ${y2}, 612 ${y2}`}/>;
        })}
        {visiblePeople.map(person => {
          const y = personPositions.get(person.key)!;
          const selected = activeSelection?.kind === 'person' && activeSelection.key === person.key;
          const next: Selection = {kind:'person', key:person.key};
          return <g key={person.key} className={`diagram-node person-node${selected?' selected-node':''}`} role="button" tabIndex={0} aria-label={`Show evidence for person ${person.name}`} aria-pressed={Boolean(selected)} onClick={()=>select(next)} onKeyDown={e=>onKey(e,next)}>
            <title>{person.name}</title><rect x="36" y={y-22} width="242" height="44" rx="12"/><circle cx="57" cy={y} r="7"/><text x="75" y={y+5}>{shorter(person.name)}</text>
          </g>;
        })}
        {visibleProcesses.map(process => {
          const y = processPositions.get(process.key)!;
          const selected = activeSelection?.kind === 'process' && activeSelection.key === process.key;
          const next: Selection = {kind:'process', key:process.key};
          return <g key={process.key} className={`diagram-node process-node${selected?' selected-node':''}`} role="button" tabIndex={0} aria-label={`Show evidence for process ${process.name}, environment ${process.environment}`} aria-pressed={Boolean(selected)} onClick={()=>select(next)} onKeyDown={e=>onKey(e,next)}>
            <title>{process.name} · {process.environment}</title><rect x="612" y={y-26} width="252" height="52" rx="12"/><circle cx="634" cy={y} r="7"/><text x="652" y={y-2}>{shorter(process.name, 25)}</text><text className="diagram-environment" x="652" y={y+16}>{shorter(process.environment, 25)}</text>
          </g>;
        })}
      </svg>
    </div>
    {(people.length > LIMIT || processes.length > LIMIT) && <p className="muted graph-help">The diagram shows the first {LIMIT} people and {LIMIT} process/environment combinations. Use the process filter to narrow it; the evidence list still includes all matching claims.</p>}
    <p className="muted graph-help">Names are grouped as text, not verified identities. Review each role and source; model-generated claims may be incorrect.</p>
    <div className="graph-evidence-heading"><h3>{label ? `Evidence for ${label}` : 'All supporting evidence'}</h3><span className="muted">{shown.length} claim{shown.length === 1 ? '' : 's'}</span></div>
    <div className="rows graph-list">{shown.map(c=><article className="claim" key={c.id}><div className="claim-top"><b>{c.person}</b><span className="pill">{c.role}</span></div><p>{c.process} · {c.environment} · {c.review_state.replaceAll('_',' ')}</p><blockquote>“{c.quote}”</blockquote><button className="link" onClick={()=>onOpen(c)}>{c.filename} · version {c.version} · passage {c.chunk_id}</button></article>)}</div>
  </div>;
}
