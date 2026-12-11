import React, {useEffect, useState} from 'react';

type Project = {name:string; description:string};
type Employee = {username:string; full_name:string; job_title:string; department:string};
type Membership = {project:string; username:string; role:'member'|'reviewer'};
type DirectoryData = {projects:Project[]; employees:Employee[]; memberships:Membership[]};
type Props = {api:(path:string, options?:RequestInit)=>Promise<any>; action:(fn:()=>Promise<void>)=>Promise<void>; busy:boolean; onProjectCreated:(name:string)=>Promise<void>};
const emptyEmployee = {username:'', full_name:'', job_title:'', department:'', password:''};
const json = (method:string, data:unknown):RequestInit => ({method, headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});

export default function Directory({api, action, busy, onProjectCreated}:Props) {
  const [data, setData] = useState<DirectoryData | null>(null);
  const [error, setError] = useState('');
  const [project, setProject] = useState({name:'', description:''});
  const [employee, setEmployee] = useState(emptyEmployee);
  const [editing, setEditing] = useState('');
  const [edit, setEdit] = useState({full_name:'', job_title:'', department:'', new_password:''});
  const [assignProject, setAssignProject] = useState<Record<string,string>>({});
  const [assignRole, setAssignRole] = useState<Record<string,string>>({});
  const [notice, setNotice] = useState('');
  async function load() {setData(await api('/api/directory')); setError('');}
  useEffect(()=>{let active=true; api('/api/directory').then(value=>{if(active)setData(value);}).catch(err=>{if(active)setError(err instanceof Error?err.message:String(err));}); return ()=>{active=false;};},[]);
  return <section className="directory"><div className="section-head"><div><p className="eyebrow">ADMINISTRATION</p><h2>Projects and employees</h2><p className="muted">Create local projects, employee logins, and project memberships. Profiles do not create expertise evidence; add evidence from Sources or Expertise.</p></div></div>
    {error && <div className="error" role="alert">{error} <button className="link" onClick={()=>void action(load)}>Retry</button></div>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {!data ? !error && <p className="empty">Loading directory…</p> : <>
    <div className="directory-grid"><div className="directory-card"><h3>Create project</h3><p className="muted">The administrator has reviewer access to every project.</p>
      <form className="directory-form" onSubmit={e=>{e.preventDefault();void action(async()=>{const result=await api('/api/directory/projects',json('POST',project));setProject({name:'',description:''});await load();await onProjectCreated(result.name);setNotice(`Project ${result.name} created and selected.`);});}}>
        <label>Project name<input required maxLength={80} value={project.name} onChange={e=>setProject({...project,name:e.target.value})} placeholder="e.g. Apollo"/></label>
        <label>Description (optional)<input maxLength={500} value={project.description} onChange={e=>setProject({...project,description:e.target.value})}/></label><button disabled={busy}>Create project</button>
      </form></div>
    <div className="directory-card"><h3>Add employee</h3><p className="muted">Give each employee a username and password. Then assign them to a project below.</p>
      <form className="directory-form" onSubmit={e=>{e.preventDefault();void action(async()=>{const created=await api('/api/directory/employees',json('POST',employee));setEmployee(emptyEmployee);await load();setNotice(`${created.full_name} added. Assign them to a project below.`);});}}>
        <label>Full name<input required maxLength={120} value={employee.full_name} onChange={e=>setEmployee({...employee,full_name:e.target.value})}/></label>
        <label>Username<input required minLength={3} maxLength={40} autoComplete="off" value={employee.username} onChange={e=>setEmployee({...employee,username:e.target.value})} placeholder="e.g. rohan.k"/></label>
        <label>Job title (optional)<input maxLength={120} value={employee.job_title} onChange={e=>setEmployee({...employee,job_title:e.target.value})}/></label>
        <label>Department (optional)<input maxLength={120} value={employee.department} onChange={e=>setEmployee({...employee,department:e.target.value})}/></label>
        <label>Initial password (at least 8 characters)<input type="password" autoComplete="new-password" required minLength={8} maxLength={256} value={employee.password} onChange={e=>setEmployee({...employee,password:e.target.value})}/></label><button disabled={busy}>Add employee</button>
      </form></div></div>
    <div className="directory-section"><h3>Projects</h3><div className="directory-list">{data.projects.map(p=><div className="row" key={p.name}><div><b>{p.name}</b><p className="muted">{p.description || 'No description'}</p></div></div>)}</div></div>
    <div className="directory-section"><h3>Employees and project access</h3><p className="muted">Member can work with assigned project material. Reviewer can also review evidence, mark critical processes and approve runbooks. Only the demo administrator manages this directory.</p>
      {data.employees.length===0 ? <p className="empty">No employees yet. Add an employee above.</p> : <div className="directory-list">{data.employees.map(person=><article className="directory-person" key={person.username}><div className="section-head"><div><b>{person.full_name}</b><p className="muted">{person.username}{person.job_title ? ` · ${person.job_title}` : ''}{person.department ? ` · ${person.department}` : ''}</p></div><button className="secondary" disabled={busy} onClick={()=>{setEditing(person.username);setEdit({full_name:person.full_name,job_title:person.job_title,department:person.department,new_password:''});}}>Edit profile</button></div>
        {editing===person.username && <form className="directory-form directory-edit" onSubmit={e=>{e.preventDefault();void action(async()=>{await api(`/api/directory/employees/${encodeURIComponent(person.username)}`,json('PUT',{...edit,new_password:edit.new_password || null}));setEditing('');setEdit({full_name:'',job_title:'',department:'',new_password:''});await load();setNotice('Employee profile updated. A changed password signs out that employee.');});}}>
          <label>Full name<input required value={edit.full_name} onChange={e=>setEdit({...edit,full_name:e.target.value})}/></label><label>Job title<input value={edit.job_title} onChange={e=>setEdit({...edit,job_title:e.target.value})}/></label><label>Department<input value={edit.department} onChange={e=>setEdit({...edit,department:e.target.value})}/></label><label>New password (leave blank to keep)<input type="password" autoComplete="new-password" minLength={8} value={edit.new_password} onChange={e=>setEdit({...edit,new_password:e.target.value})}/></label><div className="row-actions"><button disabled={busy}>Save profile</button><button type="button" className="secondary" onClick={()=>setEditing('')}>Cancel</button></div></form>}
        <div className="directory-memberships">{data.memberships.filter(m=>m.username===person.username).length===0 ? <p className="muted">No project access yet.</p> : data.memberships.filter(m=>m.username===person.username).map(m=><div className="membership" key={m.project}><span><b>{m.project}</b> · {m.role}</span><button className="text-button" disabled={busy} onClick={()=>void action(async()=>{await api(`/api/directory/projects/${encodeURIComponent(m.project)}/memberships/${encodeURIComponent(person.username)}`,{method:'DELETE'});await load();setNotice(`Removed ${person.full_name} from ${m.project}.`);})}>Remove access</button></div>)}</div>
        <form className="membership-form" onSubmit={e=>{e.preventDefault();void action(async()=>{const target=assignProject[person.username];await api(`/api/directory/projects/${encodeURIComponent(target)}/memberships/${encodeURIComponent(person.username)}`,json('PUT',{role:assignRole[person.username] || 'member'}));await load();setNotice(`${person.full_name} assigned to ${target}.`);});}}><label>Project<select required value={assignProject[person.username] || ''} onChange={e=>setAssignProject({...assignProject,[person.username]:e.target.value})}><option value="">Choose project</option>{data.projects.map(p=><option key={p.name}>{p.name}</option>)}</select></label><label>Project role<select value={assignRole[person.username] || 'member'} onChange={e=>setAssignRole({...assignRole,[person.username]:e.target.value})}><option value="member">Member</option><option value="reviewer">Reviewer</option></select></label><button disabled={busy || !assignProject[person.username]}>Assign or update role</button></form>
      </article>)}</div>}
    </div></>}
  </section>;
}
