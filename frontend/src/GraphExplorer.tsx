import React, { useEffect, useMemo, useRef, useState } from 'react';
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
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({x:0,y:0});
  const [fullScreen, setFullScreen] = useState(false);
  const [fullScreenError, setFullScreenError] = useState('');
  const graphViewRef = useRef<HTMLDivElement>(null);
  const drag = useRef<{x:number;y:number;panX:number;panY:number;moved:boolean} | null>(null);
  const suppressClick = useRef(false);
  const svgRef = useRef<SVGSVGElement>(null);
  useEffect(() => {
    const update = () => setFullScreen(document.fullscreenElement === graphViewRef.current);
    document.addEventListener('fullscreenchange', update);
    return () => document.removeEventListener('fullscreenchange', update);
  }, []);
  async function toggleFullScreen() {
    setFullScreenError('');
    try {
      if (document.fullscreenElement === graphViewRef.current) {
        await document.exitFullscreen();
      } else if (graphViewRef.current) {
        await graphViewRef.current.requestFullscreen();
        setZoom(1);
        setPan({x:0,y:0});
      }
    } catch {
      setFullScreenError('Full screen is unavailable in this browser.');
    }
  }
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
  const width = Math.max(900, Math.max(visiblePeople.length, visibleProcesses.length) * 190 + 80);
  const height = 430;
  const positions = (count: number) => (index: number) => (width - (count - 1) * 190) / 2 + index * 190;
  const personPositions = new Map(visiblePeople.map((person, index) => [person.key, positions(visiblePeople.length)(index)]));
  const processPositions = new Map(visibleProcesses.map((process, index) => [process.key, positions(visibleProcesses.length)(index)]));  const selectedClaims = selection ? claims.filter(c => selection.kind === 'person' ? personKey(c) === selection.key : processKey(c) === selection.key) : claims;
  const activeSelection = selectedClaims.length ? selection : null;
  const shown = activeSelection ? selectedClaims : claims;
  const selectedProcess = activeSelection?.kind === 'process' ? processes.find(p => p.key === activeSelection.key) : undefined;
  const label = activeSelection?.kind === 'person' ? people.find(p => p.key === activeSelection.key)?.name :
    selectedProcess ? `${selectedProcess.name} · ${selectedProcess.environment}` : undefined;
  function select(next: Selection) {
    if (suppressClick.current) { suppressClick.current = false; return; }
    setSelection(current => current?.kind === next.kind && current.key === next.key ? null : next);
  }
  function onKey(event: React.KeyboardEvent<SVGGElement>, next: Selection) {
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); select(next); }
  }
  if (!claims.length) return <p className="empty">No graph evidence for this selection. Extract and sync source evidence first.</p>;
  return <div className="graph-explorer">
    <div className="graph-view" ref={graphViewRef}>
    <div className="graph-summary"><div><h3>Explore the connections</h3><p className="muted">Select a person or task to highlight its connections. Drag to move the graph.</p></div><button className="secondary" disabled={!activeSelection} onClick={()=>setSelection(null)}>Clear selection</button></div>
    <div className="graph-toolbar"><div className="graph-legend"><span><i className="legend-person"/> People</span><span><i className="legend-process"/> Tasks and environments</span></div><div className="graph-zoom" aria-label="Graph zoom controls"><button className="secondary" aria-label="Zoom out" onClick={()=>setZoom(z=>Math.max(.5,z/1.25))}>−</button><span aria-live="polite">{Math.round(zoom*100)}%</span><button className="secondary" aria-label="Zoom in" onClick={()=>setZoom(z=>Math.min(5,z*1.25))}>+</button><button className="secondary" onClick={()=>{setZoom(1);setPan({x:0,y:0});}}>Fit graph</button><button className="secondary" aria-pressed={fullScreen} onClick={()=>void toggleFullScreen()}>{fullScreen?'Exit full screen':'Full screen'}</button></div></div>
    {fullScreenError && <p className="error" role="alert">{fullScreenError}</p>}
    <div className="graph-canvas graph-interactive" aria-label="Interactive knowledge graph">
      <svg ref={svgRef} viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="xMidYMid meet" role="group" aria-label="People connected to tasks. Use zoom controls or drag to explore."
        onPointerDown={e=>{if(e.button!==0)return; suppressClick.current=false;drag.current={x:e.clientX,y:e.clientY,panX:pan.x,panY:pan.y,moved:false};}}
        onPointerMove={e=>{const d=drag.current;if(!d || !svgRef.current)return;const dx=e.clientX-d.x,dy=e.clientY-d.y;if(Math.hypot(dx,dy)>4){d.moved=true;e.currentTarget.setPointerCapture(e.pointerId);}if(d.moved){const rect=svgRef.current.getBoundingClientRect();const scale=Math.min(rect.width/width,rect.height/height);setPan({x:d.panX+dx/scale,y:d.panY+dy/scale});}}}
        onPointerUp={()=>{if(drag.current?.moved){suppressClick.current=true;window.setTimeout(()=>{suppressClick.current=false;},0);}drag.current=null;}}
        onPointerCancel={()=>{drag.current=null;}}
        onWheel={e=>{e.preventDefault();setZoom(z=>Math.max(.5,Math.min(5,z*(e.deltaY<0?1.15:1/1.15))));}}>
        <g transform={`translate(${pan.x} ${pan.y}) translate(${width/2} ${height/2}) scale(${zoom}) translate(${-width/2} ${-height/2})`}>
        <text className="graph-column-label" x="22" y="28">PEOPLE</text>
        <text className="graph-column-label" x="22" y="330">TASKS AND ENVIRONMENTS</text>
        {edges.map(edge => {
          const x1 = personPositions.get(edge.person), x2 = processPositions.get(edge.process);
          if (x1 === undefined || x2 === undefined) return null;
          const highlighted = !activeSelection || (activeSelection.kind === 'person' ? activeSelection.key === edge.person : activeSelection.key === edge.process);
          return <path key={JSON.stringify([edge.person,edge.process])} className={highlighted ? 'graph-edge' : 'graph-edge dimmed'} d={`M ${x1} 100 C ${x1} 200, ${x2} 220, ${x2} 350`}/>;
        })}
        {visiblePeople.map(person => {
          const x = personPositions.get(person.key)!;
          const selected = activeSelection?.kind === 'person' && activeSelection.key === person.key;
          const related = !activeSelection || selected || (activeSelection.kind === 'process' && edges.some(e=>e.person===person.key && e.process===activeSelection.key));
          const next: Selection = {kind:'person', key:person.key};
          return <g key={person.key} className={`diagram-node person-node${selected?' selected-node':''}${related?'':' node-dimmed'}`} role="button" tabIndex={0} aria-label={`Show evidence for person ${person.name}`} aria-pressed={Boolean(selected)} onClick={()=>select(next)} onKeyDown={e=>onKey(e,next)}>
            <title>{person.name}</title><rect x={x-82} y="52" width="164" height="48" rx="12"/><text textAnchor="middle" x={x} y="82">{shorter(person.name, 20)}</text>
          </g>;
        })}
        {visibleProcesses.map(process => {
          const x = processPositions.get(process.key)!;
          const selected = activeSelection?.kind === 'process' && activeSelection.key === process.key;
          const related = !activeSelection || selected || (activeSelection.kind === 'person' && edges.some(e=>e.person===activeSelection.key && e.process===process.key));
          const next: Selection = {kind:'process', key:process.key};
          return <g key={process.key} className={`diagram-node process-node${selected?' selected-node':''}${related?'':' node-dimmed'}`} role="button" tabIndex={0} aria-label={`Show evidence for process ${process.name}, environment ${process.environment}`} aria-pressed={Boolean(selected)} onClick={()=>select(next)} onKeyDown={e=>onKey(e,next)}>
            <title>{process.name} · {process.environment}</title><rect x={x-84} y="350" width="168" height="58" rx="12"/><text textAnchor="middle" x={x} y="373">{shorter(process.name, 20)}</text><text className="diagram-environment" textAnchor="middle" x={x} y="393">{shorter(process.environment, 20)}</text>
          </g>;
        })}
        </g>
      </svg>
    </div>
    {(people.length > LIMIT || processes.length > LIMIT) && <p className="muted graph-help">The diagram shows the first {LIMIT} people and {LIMIT} process/environment combinations. Use the process filter to narrow it; the evidence list still includes all matching claims.</p>}
    </div>
    <p className="muted graph-help">Names are grouped as text, not verified identities. Review each role and source; model-generated claims may be incorrect.</p>
    <details className="graph-evidence"><summary>{label ? `Supporting evidence for ${label}` : 'Supporting evidence'} <span>{shown.length} {shown.length === 1 ? 'statement' : 'statements'}</span></summary>
    <div className="rows graph-list">{shown.map(c=><article className="claim" key={c.id}><div className="claim-top"><b>{c.person}</b><span className="pill">{c.role}</span></div><p>{c.process} · {c.environment} · {c.review_state.replaceAll('_',' ')}</p><blockquote>“{c.quote}”</blockquote><button className="link" onClick={()=>onOpen(c)}>{c.filename} · version {c.version} · passage {c.chunk_id}</button></article>)}</div></details>
  </div>;
}
