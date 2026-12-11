"""Local administrator tools for projects, employee logins and memberships."""
import base64
import hashlib
import os
import re
import secrets
import sqlite3
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from backend.sources import authorize, current_user, database, project_roles, timestamp, users

router = APIRouter(prefix="/api/directory")
ITERATIONS = 310_000


def hash_password(password):
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password, encoded):
    try:
        algorithm, rounds, salt, digest = encoded.split("$")
        if algorithm != "pbkdf2_sha256" or not 100_000 <= int(rounds) <= 1_000_000:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt, validate=True), int(rounds))
        return secrets.compare_digest(actual, base64.b64decode(digest, validate=True))
    except (ValueError, TypeError):
        return False


def admin(authorization):
    user = current_user(authorization)
    if user != "reviewer":
        raise HTTPException(403, "Administrator permission required")
    return user


def clean(value, label):
    value = " ".join(value.split())
    if not value:
        raise HTTPException(422, f"{label} is required")
    return value


class NewProject(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)


class Employee(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    job_title: str = Field(default="", max_length=120)
    department: str = Field(default="", max_length=120)


class NewEmployee(Employee):
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=8, max_length=256)


class EditEmployee(Employee):
    new_password: str | None = Field(default=None, min_length=8, max_length=256)


class Membership(BaseModel):
    role: Literal["member", "reviewer"]


def project_name(conn, name):
    defaults = {p.casefold(): p for memberships in users.values() for p in memberships}
    if name.casefold() in defaults:
        return defaults[name.casefold()]
    row = conn.execute("SELECT name FROM managed_projects WHERE name=? COLLATE NOCASE", (name,)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    return row["name"]


@router.get("")
def directory(authorization: str | None = Header(None)):
    admin(authorization)
    with database() as conn:
        projects = [{"name": p, "description": "Built-in demonstration project"} for p in sorted(users["reviewer"])]
        projects.extend(dict(row) for row in conn.execute("SELECT name,description FROM managed_projects ORDER BY name"))
        employees = [dict(row) for row in conn.execute("SELECT username,full_name,job_title,department,created_at,updated_at FROM employees ORDER BY full_name,username")]
        memberships = [dict(row) for row in conn.execute("SELECT project,username,role FROM project_memberships ORDER BY project,username")]
    return {"projects": projects, "employees": employees, "memberships": memberships}


@router.get("/me")
def me(authorization: str | None = Header(None)):
    user = current_user(authorization)
    with database() as conn:
        employee = conn.execute("SELECT full_name FROM employees WHERE username=?", (user,)).fetchone()
    return {"username": user, "full_name": employee["full_name"] if employee else user,
            "projects": project_roles(user), "is_admin": user == "reviewer"}


@router.get("/projects/{project}/members")
def project_members(project: str, authorization: str | None = Header(None)):
    authorize(project, authorization)
    with database() as conn:
        members = [dict(row) for row in conn.execute("""SELECT e.full_name, m.role
          FROM project_memberships m JOIN employees e ON e.username=m.username
          WHERE m.project=? ORDER BY e.full_name COLLATE NOCASE, e.username""", (project,))]
    members.extend({"full_name": username, "role": roles[project]}
                   for username, roles in users.items() if project in roles)
    return members


@router.post("/projects")
def create_project(body: NewProject, authorization: str | None = Header(None)):
    actor = admin(authorization)
    name = clean(body.name, "Project name")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]*", name) or name in {".", ".."}:
        raise HTTPException(422, "Use letters, numbers, spaces, dots, hyphens or underscores in the project name")
    if name.casefold() in {p.casefold() for memberships in users.values() for p in memberships}:
        raise HTTPException(409, "A project with this name already exists")
    try:
        with database() as conn:
            conn.execute("INSERT INTO managed_projects VALUES(?,?,?,?)", (name, body.description.strip(), actor, timestamp()))
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "A project with this name already exists") from exc
    return {"name": name, "description": body.description.strip()}


@router.post("/employees")
def create_employee(body: NewEmployee, authorization: str | None = Header(None)):
    admin(authorization)
    username = body.username.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", username):
        raise HTTPException(422, "Username must contain 3–40 letters, numbers, dots, hyphens or underscores")
    if username in users:
        raise HTTPException(409, "This username is reserved for a demo account")
    name, stamp = clean(body.full_name, "Employee name"), timestamp()
    encoded = hash_password(body.password)
    try:
        with database() as conn:
            conn.execute("INSERT INTO employees VALUES(?,?,?,?,?,?,?)", (username, name, body.job_title.strip(), body.department.strip(), encoded, stamp, stamp))
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "This username already exists") from exc
    return {"username": username, "full_name": name}


@router.put("/employees/{username}")
def edit_employee(username: str, body: EditEmployee, authorization: str | None = Header(None)):
    admin(authorization)
    name = clean(body.full_name, "Employee name")
    with database() as conn:
        row = conn.execute("SELECT password_hash FROM employees WHERE username=?", (username,)).fetchone()
        if not row:
            raise HTTPException(404, "Employee not found")
        encoded = hash_password(body.new_password) if body.new_password is not None else row["password_hash"]
        conn.execute("UPDATE employees SET full_name=?,job_title=?,department=?,password_hash=?,updated_at=? WHERE username=?", (name, body.job_title.strip(), body.department.strip(), encoded, timestamp(), username))
    if body.new_password is not None:
        from backend.sources import sessions
        for token, session_user in list(sessions.items()):
            if session_user == username.lower():
                sessions.pop(token, None)
    return {"username": username.lower(), "full_name": name}


@router.put("/projects/{project}/memberships/{username}")
def assign_member(project: str, username: str, body: Membership, authorization: str | None = Header(None)):
    admin(authorization)
    with database() as conn:
        project = project_name(conn, project)
        employee = conn.execute("SELECT username FROM employees WHERE username=?", (username,)).fetchone()
        if not employee:
            raise HTTPException(404, "Employee not found")
        username = employee["username"]
        conn.execute("""INSERT INTO project_memberships(project,username,role,created_at) VALUES(?,?,?,?)
          ON CONFLICT(project,username) DO UPDATE SET role=excluded.role""", (project, username, body.role, timestamp()))
    return {"project": project, "username": username, "role": body.role}


@router.delete("/projects/{project}/memberships/{username}")
def remove_member(project: str, username: str, authorization: str | None = Header(None)):
    admin(authorization)
    with database() as conn:
        project = project_name(conn, project)
        cursor = conn.execute("DELETE FROM project_memberships WHERE project=? AND username=?", (project, username))
        if not cursor.rowcount:
            raise HTTPException(404, "Project membership not found")
    return {"status": "removed"}
