import json
import logging
import os
import socket
import threading
import time
import uuid

import httpx
from fastapi import HTTPException

import pki
from db import audit, cache_grants, connection, now

LOG = logging.getLogger("netstorage")
LOCK = threading.RLock()
STARTED = time.monotonic()
FIRST_SEEN = {}
JOB_NAMESPACE = uuid.uuid4().hex


def rpc(route, body=None, timeout=30):
    try:
        response = httpx.post(os.getenv("SAMBA_AGENT", "http://samba:9001") + route, json=body or {},
                              headers={"X-Internal-Token": os.environ["INTERNAL_RPC_SECRET"]}, timeout=timeout)
    except httpx.RequestError as error:
        raise HTTPException(503, "Samba agent is unavailable") from error
    if response.is_error:
        raise HTTPException(response.status_code, response.json().get("detail", "Samba operation failed"))
    return response.json()


def queue(db, kind, payload, actor, ip):
    return db.execute("""INSERT INTO jobs(type, status, payload_json, actor, ip, created_at)
                         VALUES (?, 'queued', ?, ?, ?, ?)""",
                      (kind, json.dumps(payload), actor, ip, now())).lastrowid


def reconcile_later(actor, ip):
    with connection() as db:
        return queue(db, "reconcile", [], actor, ip)


def check_jobs():
    with LOCK:
        with connection() as db:
            job = db.execute("""SELECT * FROM jobs WHERE status IN ('queued', 'running')
                                ORDER BY id LIMIT 1""").fetchone()
        if not job:
            return
        identifier = f"{JOB_NAMESPACE}:{job['id']}"
        if job["status"] == "queued":
            payload = json.loads(job["payload_json"])
            with connection() as db:
                mapping = {row["id"]: row["sid"] for row in db.execute(
                    "SELECT id,sid FROM users WHERE role='user' AND is_active=1 AND deleted_at IS NULL AND provisioned=1")}
            if any(row["user_id"] not in mapping for row in payload):
                finish(job, {"status": "failed", "error": "A user no longer accepts new grants", "progress": 0})
                return
            requests = [{"path": entry["path"], "sid": mapping[entry["user_id"]], "access": entry.get("access"),
                         "override": entry.get("override", False), "recursive": entry.get("recursive", False)}
                        for entry in payload]
            state = rpc("/run-job", {"job_id": identifier, "requests": requests})
            state = {**state, "status": state["status"] if state["status"] in ("done", "failed") else "running"}
        else:
            state = rpc("/job", {"job_id": identifier})
            if state["status"] == "missing":
                state = {"status": "queued", "progress": 0}
        finish(job, state)


def finish(job, state):
    status = state["status"]
    terminal = status in ("done", "failed")
    with connection() as db:
        if status == "done":
            cache_grants(db, state["result"])
        db.execute("UPDATE jobs SET status=?, progress=?, finished_at=?, error=? WHERE id=?",
                   (status, state["progress"], now() if terminal else None, state.get("error"), job["id"]))
        if terminal:
            audit(db, job["actor"], f"fs.{job['type']}.{status}", job["id"],
                  {"error": state["error"]} if state.get("error") else {}, job["ip"])
        if status == "failed" and job["type"] == "apply":
            queue(db, "reconcile", [], "system", "")


def sync_certificates():
    with LOCK, pki.LOCK, connection() as db:
        expired = pki.expire(db)
        if expired:
            audit(db, "system", "cert.expired", details={"count": expired})
        pki.synchronize_allowlist(db)
        pending = list(db.execute("""SELECT c.id, u.username FROM certificates c JOIN users u ON u.id=c.user_id
                                     WHERE c.kick_pending=1"""))
    for entry in pending:
        try:
            rpc("/kick", {"username": entry["username"]}, timeout=5)
        except HTTPException:
            continue
        with connection() as db:
            db.execute("UPDATE certificates SET kick_pending=0 WHERE id=?", (entry["id"],))


def schedule_reconcile():
    with connection() as db:
        latest = db.execute("SELECT MAX(created_at) FROM jobs WHERE type='reconcile'").fetchone()[0]
        if latest is None or latest < now() - 6 * 3600:
            queue(db, "reconcile", [], "system", "")


def ping(service, host, port, path=None):
    ready = False
    try:
        if path:
            ready = httpx.get(f"http://{host}:{port}{path}", timeout=2).is_success
        else:
            with socket.create_connection((host, port), timeout=2):
                ready = True
    except (OSError, httpx.RequestError):
        pass
    if ready:
        uptime = int(time.monotonic() - FIRST_SEEN.setdefault(service, time.monotonic()))
    else:
        FIRST_SEEN.pop(service, None)
        uptime = 0
    return {"status": "ok" if ready else "unavailable", "uptime": uptime}
