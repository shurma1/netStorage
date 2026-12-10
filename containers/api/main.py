import asyncio
import json
import logging
import os
import sqlite3
import time
from contextlib import asynccontextmanager, suppress
from ipaddress import ip_address
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

import auth
from cpu import CpuUsage
from db import audit, cache_grants, connection, initialize, now, reserve
from operations import (LOCK, STARTED, check_jobs, ping, queue, reconcile_later, rpc,
                        schedule_reconcile)

LOG = logging.getLogger("netstorage")
CPU = CpuUsage()


async def periodic(action, delay):
    while True:
        try:
            await asyncio.to_thread(action)
        except Exception:
            LOG.exception("Background operation %s failed", action.__name__)
        await asyncio.sleep(delay)


@asynccontextmanager
async def lifespan(app):
    ip_address(os.environ["SERVER_IP"])
    initialize()
    tasks = [asyncio.create_task(periodic(action, delay)) for action, delay in
             ((CPU.sample, 1), (check_jobs, 1), (schedule_reconcile, 300))]
    yield
    for task in tasks:
        task.cancel()
    for task in tasks:
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="NetStorage", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.include_router(auth.router)
API = "/api/v1"
Admin = Annotated[sqlite3.Row, Depends(auth.administrator)]
PathText = Annotated[str, StringConstraints(max_length=4000)]


def password_chars(value):
    if any(char in value for char in "\x00\r\n"):
        raise ValueError("Password cannot contain line breaks")
    return value


Username = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,30}$")]
Password = Annotated[str, StringConstraints(min_length=15, max_length=128), AfterValidator(password_chars)]

USER_DETAILS = """SELECT u.id, u.username, u.uid, u.role, u.is_active, u.created_at, u.updated_at
                  FROM users u"""


class NewUser(BaseModel):
    username: Username
    password: Password


class UpdateUser(BaseModel):
    username: Username | None = None
    password: Password | None = None
    is_active: bool | None = None


class GrantTarget(BaseModel):
    user_id: int = Field(gt=0)
    path: PathText


class Grant(GrantTarget):
    access: Literal["ro", "rw", "none"]
    override: bool = False


class Draft(BaseModel):
    changes: list[Grant] = Field(default_factory=list, max_length=256)
    deletes: list[GrantTarget] = Field(default_factory=list, max_length=256)


class CreateDirectory(BaseModel):
    parent: PathText
    name: str = Field(min_length=1, max_length=255)


class Target(BaseModel):
    path: PathText


class Rename(Target):
    name: str = Field(min_length=1, max_length=255)


@app.exception_handler(RequestValidationError)
async def validation_error(request, error):
    fields = ["/".join(str(part) for part in item["loc"]) for item in error.errors()]
    return JSONResponse({"detail": "Invalid request fields", "fields": fields}, status_code=422)


@app.get("/health")
def health():
    with connection() as db:
        db.execute("SELECT id FROM uid_counter").fetchone()
    return {"status": "ok"}


@app.get("/internal/cert-check", status_code=204)
def cert_check(user=Depends(auth.certificate_user)):
    return Response(status_code=204)


def active_user(db, identifier):
    target = db.execute("""SELECT * FROM users WHERE id=? AND deleted_at IS NULL AND provisioned=1""",
                        (identifier,)).fetchone()
    if not target:
        raise HTTPException(404, "User not found")
    return target


def provision(login, password, role):
    with LOCK, connection() as db:
        user = reserve(db, login, role)
    if user["role"] != role or user["deleted_at"] or (user["provisioned"] and role != "admin"):
        raise HTTPException(409, "Username already in use")
    if user["provisioned"]:
        return user
    result = rpc("/create", {"username": login, "password": password, "uid": user["uid"], "role": role}, timeout=60)
    with connection() as db:
        return db.execute("""UPDATE users SET sid=?, provisioned=1, updated_at=?
                             WHERE id=? RETURNING *""",
                          (result["sid"], now(), user["id"])).fetchone()


@app.get(API + "/users")
def users(actor: Admin, search: str = Query("", max_length=80), q: str = Query("", max_length=80),
          page: int = Query(1, ge=1, le=10000), active: bool | None = None):
    filters = ["u.deleted_at IS NULL", "u.provisioned=1", "instr(u.username, lower(?)) > 0 OR ? = ''"]
    value = search or q
    values = [value, value]
    if active is not None:
        filters.append("u.is_active=?")
        values.append(active)
    where = " AND ".join(f"({condition})" for condition in filters)
    with connection() as db:
        result = db.execute(f"{USER_DETAILS} WHERE {where} ORDER BY u.username LIMIT 51 OFFSET ?",
                            (*values, (page - 1) * 50)).fetchall()
    return {"items": [dict(row) for row in result[:50]], "page": page, "has_more": len(result) > 50}


@app.get(API + "/users/by-username/{username}")
def user_by_username(username: Username, actor: Admin):
    with connection() as db:
        user = db.execute(f"{USER_DETAILS} WHERE u.username=? AND u.deleted_at IS NULL AND u.provisioned=1",
                          (username,)).fetchone()
    if user is None:
        raise HTTPException(404, "User not found")
    return dict(user)


@app.post(API + "/users", status_code=201)
def create(body: NewUser, request: Request, actor: Admin):
    if body.username in {"root", "nobody", "netstorage", "netstorage-svc"}:
        raise HTTPException(422, "Reserved username")
    with LOCK:
        user = provision(body.username, body.password, "user")
        with connection() as db:
            audit(db, actor["username"], "user.create", user["username"], ip=auth.address(request))
    return {"id": user["id"], "username": user["username"], "uid": user["uid"]}


@app.patch(API + "/users/{identifier}")
def update(identifier: int, body: UpdateUser, request: Request, actor: Admin):
    with LOCK:
        with connection() as db:
            user = active_user(db, identifier)
            if user["role"] == "admin":
                raise HTTPException(403, "The administrator cannot be edited")
            if body.username in {"root", "nobody", "netstorage", "netstorage-svc"}:
                raise HTTPException(422, "Reserved username")
            new_login = body.username or user["username"]
            if new_login != user["username"] and db.execute("SELECT id FROM users WHERE username=?", (new_login,)).fetchone():
                raise HTTPException(409, "Username already in use")
        active = user["is_active"] if body.is_active is None else body.is_active
        rpc("/update", {"username": user["username"], "sid": user["sid"], "new_username": new_login,
                        "password": body.password, "is_active": bool(active)}, timeout=60)
        with connection() as db:
            db.execute("UPDATE users SET username=?, is_active=?, updated_at=? WHERE id=?",
                       (new_login, active, now(), identifier))
            job_id = queue(db, "rename", [], actor["username"], auth.address(request)) if new_login != user["username"] else None
            audit(db, actor["username"], "user.update", new_login,
                  {"active": bool(active), "password_changed": body.password is not None}, auth.address(request))
    return {"id": identifier, "username": new_login, "is_active": bool(active), "job_id": job_id}


@app.delete(API + "/users/{identifier}")
def delete(identifier: int, request: Request, actor: Admin):
    with LOCK:
        with connection() as db:
            user = active_user(db, identifier)
            if user["role"] == "admin":
                raise HTTPException(403, "The administrator cannot be deleted")
        result = rpc("/delete", {"username": user["username"]}, timeout=60)
        with connection() as db:
            db.execute("UPDATE users SET deleted_at=?, username=?, is_active=0 WHERE id=?",
                       (now(), f"deleted:{identifier}:{user['username']}", identifier))
            cache_grants(db, result)
            audit(db, actor["username"], "user.delete", user["username"], ip=auth.address(request))
    return {"deleted": True}


@app.get(API + "/fs/tree")
def tree(actor: Admin, path: PathText = "", include_access: bool = False):
    if not include_access:
        return rpc("/tree", {"path": path})

    entries = rpc("/tree", {"path": path, "include_access": True})
    if not any(entry.get("access") for entry in entries):
        return entries

    with connection() as db:
        users_by_sid = {row["sid"]: row for row in db.execute(
            """SELECT id, username, role, sid FROM users
               WHERE is_active=1 AND provisioned=1 AND deleted_at IS NULL AND sid IS NOT NULL""")}
    for entry in entries:
        if "access" not in entry:
            continue
        access = []
        for grant in entry["access"]:
            user = users_by_sid.get(grant["sid"])
            if user is None:
                continue
            access.append({"user_id": user["id"], "username": user["username"], "access": grant["access"],
                           "direct_access": None if user["role"] == "admin" else grant["direct_access"],
                           "overrides_parent": user["role"] == "user" and grant.get("overrides_parent", False)})
        entry["access"] = sorted(access, key=lambda grant: grant["username"])
    return entries


@app.get(API + "/fs/permissions")
def permissions(actor: Admin, path: PathText = ""):
    return rpc("/permissions", {"path": path})


@app.get(API + "/fs/grants")
def grants(actor: Admin, user: int):
    with connection() as db:
        active_user(db, user)
        rows = [dict(row) for row in db.execute("SELECT * FROM grants WHERE user_id=? ORDER BY path", (user,))]
        state = db.execute("SELECT value FROM state WHERE key='grant_drift'").fetchone()
    return {"items": rows, "drift": json.loads(state["value"]) if state else []}


@app.post(API + "/fs/permissions/apply", status_code=202)
def apply(body: Draft, request: Request, actor: Admin):
    return queue_permission_draft(body, request, actor)


@app.post(API + "/fs/permissions/apply-recursive", status_code=202)
def apply_recursive(body: Draft, request: Request, actor: Admin):
    return queue_permission_draft(body, request, actor, recursive=True)


def queue_permission_draft(body, request, actor, *, recursive=False):
    entries = [item.model_dump() for item in (*body.changes, *body.deletes)]
    if not entries:
        raise HTTPException(422, "There are no permission changes")
    if len({(entry["path"], entry["user_id"]) for entry in entries}) != len(entries):
        raise HTTPException(422, "Each path and user can occur only once")
    with LOCK, connection() as db:
        checks = []
        for entry in entries:
            user = active_user(db, entry["user_id"])
            if user["role"] != "user" or not user["is_active"]:
                raise HTTPException(403, "Grants require an active regular user")
            if recursive:
                entry["recursive"] = True
            checks.append({"path": entry["path"], "sid": user["sid"], "access": entry.get("access"),
                           "override": entry.get("override", False), "recursive": recursive})
        rpc("/validate", {"requests": checks})
        identifier = queue(db, "apply", entries, actor["username"], auth.address(request))
        audit(db, actor["username"], "fs.apply.queued", identifier, {"count": len(entries)}, auth.address(request))
    return {"job_id": identifier}


@app.post(API + "/fs/reconcile", status_code=202)
def reconcile(request: Request, actor: Admin):
    return {"job_id": reconcile_later(actor["username"], auth.address(request))}


def fs_mutation(action, body, request, actor):
    result = rpc(f"/fs/{action}", body.model_dump())
    with connection() as db:
        audit(db, actor["username"], f"fs.{action}", result.get("path", getattr(body, "path", "")),
              ip=auth.address(request))
        if action in ("rename", "delete"):
            result["job_id"] = queue(db, "reconcile", [], actor["username"], auth.address(request))
    return result


@app.post(API + "/fs/mkdir", status_code=201)
def mkdir(body: CreateDirectory, request: Request, actor: Admin):
    return fs_mutation("mkdir", body, request, actor)


@app.post(API + "/fs/rename")
def rename(body: Rename, request: Request, actor: Admin):
    return fs_mutation("rename", body, request, actor)


@app.post(API + "/fs/delete")
def remove(body: Target, request: Request, actor: Admin):
    return fs_mutation("delete", body, request, actor)


@app.get(API + "/jobs/{identifier}")
async def job(identifier: int, actor: Admin, wait: int = Query(0, ge=0, le=15),
              progress: int = Query(-1, ge=-1, le=100)):
    for _ in range(wait + 1):
        with connection() as db:
            value = db.execute("""SELECT id, type, status, progress, error, created_at, finished_at
                                  FROM jobs WHERE id=?""", (identifier,)).fetchone()
        if not value:
            raise HTTPException(404, "Job not found")
        if value["progress"] != progress or value["status"] in ("done", "failed") or not wait:
            break
        await asyncio.sleep(1)
    return dict(value)


def disk_usage():
    fs = os.statvfs("/app/data")
    total = fs.f_frsize * fs.f_blocks
    used = total - fs.f_frsize * fs.f_bfree
    free = fs.f_frsize * fs.f_bavail
    return {"total": total, "used": used, "free": free, "percent": round(100 * used / max(used + free, 1))}


class SmbAccess(BaseModel):
    allowed_ips: list[Annotated[str, StringConstraints(max_length=45)]] = Field(max_length=256)


def network_settings(request, access):
    return {"client_ip": auth.address(request), "admin_ip": str(ip_address(os.environ["SERVER_IP"])), **access}


@app.get(API + "/settings/network")
def get_network_settings(request: Request, actor: Admin):
    return network_settings(request, rpc("/smb-access", timeout=10))


@app.patch(API + "/settings/network")
def update_network_settings(body: SmbAccess, request: Request, actor: Admin):
    with LOCK:
        access = rpc("/smb-access/apply", body.model_dump(), timeout=20)
        settings = network_settings(request, access)
        with connection() as db:
            audit(db, actor["username"], "smb.allowlist.update", "445", access, auth.address(request))
        return settings


@app.get(API + "/system/status")
def status(actor: Admin):
    try:
        samba = rpc("/status", timeout=4)
        samba_status = {"status": "ok", "uptime": samba["uptime"]}
    except HTTPException:
        samba, samba_status = {}, {"status": "unavailable", "uptime": 0}
    services = {"api": {"status": "ok", "uptime": int(time.monotonic() - STARTED)}, "samba": samba_status,
                "web": ping("web", "web", 8081, "/health")}
    with connection() as db:
        jobs = [dict(row) for row in db.execute("""SELECT id,type,status,progress,error,created_at,finished_at
                                                  FROM jobs ORDER BY id DESC LIMIT 25""")]
    return {"services": services, "cpu_percent": CPU.percent, "disks": {"system": disk_usage(), "storage": samba.get("disk")},
            "sessions": samba.get("sessions", []), "jobs": jobs}


@app.get(API + "/audit")
def logs(actor: Admin, action: str = "", username: str = "", before: int = 0,
         limit: int = Query(50, ge=1, le=200)):
    with connection() as db:
        rows = db.execute("""SELECT * FROM audit_logs WHERE (?='' OR instr(action, ?) > 0)
                             AND (?='' OR actor=?) AND (?=0 OR id<?) ORDER BY id DESC LIMIT ?""",
                          (action, action, username, username, before, before, limit)).fetchall()
    return [{**dict(row), "details": json.loads(row["details_json"])} for row in rows]
