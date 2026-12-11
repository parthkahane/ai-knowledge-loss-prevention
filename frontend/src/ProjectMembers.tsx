import React, { useEffect, useRef, useState } from 'react';

type Member = {full_name: string; role: string};
type Props = {project: string; api: (path: string) => Promise<Member[]>};

export default function ProjectMembers({project, api}: Props) {
  const apiRef = useRef(api);
  apiRef.current = api;
  const [members, setMembers] = useState<Member[] | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let active = true;
    let inFlight = false;
    async function load() {
      if (inFlight) return;
      inFlight = true;
      try {
        const result = await apiRef.current(`/api/directory/projects/${encodeURIComponent(project)}/members`);
        if (active) { setMembers(result); setError(false); }
      } catch {
        if (active) { setMembers(null); setError(true); }
      } finally { inFlight = false; }
    }
    setMembers(null); setError(false);
    void load();
    const timer = window.setInterval(load, 5000);
    return () => { active = false; window.clearInterval(timer); };
  }, [project]);
  return <div className="project-members">
    <span className="project-members-label">Project members</span>
    {error ? <p role="status">Unable to load members. Check the connection and restart the backend if needed.</p> :
      members === null ? <p role="status">Loading…</p> :
      members.length === 0 ? <p>No assigned members yet.</p> :
      <ul aria-label="Assigned project members">{members.map((member, index)=><li key={index}><span className="member-dot" aria-hidden="true"/>{member.full_name}<span className="member-role">{member.role === 'reviewer' ? 'Reviewer' : 'Member'}</span></li>)}</ul>}
  </div>;
}
