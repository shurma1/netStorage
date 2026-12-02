import hmac
import json
import logging
import os
import signal
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from samba import NTSTATUSError, ntstatus

import accounts
import files
import policy

STARTED = time.monotonic()
TOKEN = os.environ["INTERNAL_RPC_SECRET"]
LOCK = threading.Lock()
TASKS = {}
MAX_BODY = 2 * 1024 * 1024
LOG = logging.getLogger("agent")


def sessions():
    status = json.loads(accounts.run("smbstatus", "--json").stdout)
    return list(status.get("sessions", {}).values())


def kick(login):
    for session in sessions():
        if session.get("username") == login:
            pid = int(session["server_id"]["pid"])
            if pid <= 1:
                continue
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass


def usage(location):
    fs = os.statvfs(location)
    total = fs.f_frsize * fs.f_blocks
    used = total - fs.f_frsize * fs.f_bfree
    free = fs.f_frsize * fs.f_bavail
    return {"total": total, "used": used, "free": free, "percent": round(100 * used / max(used + free, 1))}


def validate(requests, records, directory_at):
    regular = {data["sid"] for data in records.values() if data["role"] == "user"}
    overrides = {}
    for request in requests:
        location = policy.path(request["path"])
        sid = request["sid"]
        if not location or sid not in regular:
            raise policy.Problem(403, "Grants require a non-root path and a regular user")
        owner = records.get(location[0])
        if owner and owner["sid"] != sid:
            raise policy.Problem(403, "Grants inside another user's home are unavailable")
        if owner and len(location) == 1:
            raise policy.Problem(403, "Home access is managed by NetStorage")
        access = request.get("access")
        directory = directory_at(location)
        if access == "rw" and not directory:
            raise policy.Problem(422, "Write access is available only on folders")
        overrides[location, sid] = {"rw": policy.MODIFY, "ro": policy.READ, None: None}[access]
    return overrides


def reconcile(conn, records, requests=(), scrub=(), report=lambda progress: None):
    entries = files.snapshot(conn)
    regular = {data["sid"] for data in records.values() if data["role"] == "user"}
    home_paths = {(login,): data["sid"] for login, data in records.items()
                  if data["role"] == "user" and (login,) in entries}

    def directory_at(location):
        if location not in entries:
            raise policy.Problem(404, "Grant target not found")
        return entries[location][0]

    overrides = validate(requests, records, directory_at)
    report(20)
    changes, grants, drift = policy.plan(entries, regular, home_paths, overrides, scrub)
    total = len(changes)
    # Publish explicit grants before derived ACEs so an interrupted job can reconcile.
    targets = {location for location, _ in overrides}
    ordered = sorted(changes, key=lambda value: (value not in targets, len(value)))
    for index, location in enumerate(ordered, 1):
        files.set_acl(conn, location, changes[location])
        report(20 + 79 * index // total)
    return {"grants": grants, "drift": drift}


def create(body, records, conn):
    login = policy.username(body["username"])
    uid = int(body["uid"])
    role = body["role"]
    if uid < 10000 or role not in ("admin", "user"):
        raise policy.Problem(422, "Invalid UID or account role")
    current = records.get(login)
    if current and (current["uid"] != uid or current["role"] != role):
        raise policy.Problem(409, "Account already exists")
    if not current and role == "user" and os.path.lexists(f"{files.ROOT}/{login}"):
        raise policy.Problem(409, "Home path already exists")
    if role == "admin" and any(record["role"] == "admin" and user != login for user, record in records.items()):
        raise policy.Problem(409, "An administrator already exists")
    accounts.unix_account(login, uid)
    accounts.password(login, body["password"])
    sid = accounts.sid(login)
    records[login] = {"uid": uid, "sid": sid, "role": role}
    accounts.save(records)
    if role == "admin":
        service = accounts.sid("netstorage-svc")
        files.set_acl(conn, (), [
            policy.ace(service, policy.FULL, policy.INHERIT | policy.INHERIT_ONLY),
            policy.ace(service, policy.FULL),
            policy.ace(policy.SYSTEM, policy.FULL, policy.INHERIT),
            policy.ace(sid, policy.MODIFY, policy.INHERIT),
            policy.ace(policy.OWNER_RIGHTS, policy.READ_CONTROL, policy.INHERIT),
        ])
    else:
        root_aces = [entry for entry in files.descriptor_aces(files.read_acl(conn, ())) if entry[0] != sid]
        files.set_acl(conn, (), root_aces + [policy.ace(sid, policy.READ)])
        if not os.path.lexists(f"{files.ROOT}/{login}"):
            conn.mkdir(login)
        location = (login,)
        aces = [entry for entry in files.descriptor_aces(files.read_acl(conn, location)) if entry[0] != sid]
        aces.insert(0, policy.ace(sid, policy.MODIFY, policy.INHERIT))
        files.set_acl(conn, location, aces, owner=sid)
    return {"sid": sid}


def update(body, records, conn):
    login = policy.username(body["username"])
    target = policy.username(body.get("new_username") or login)
    record = records.get(login)
    if not record:
        match = records.get(target)
        if not match or match["sid"] != body.get("sid"):
            raise policy.Problem(404, "Account not found")
        login, record = target, match
    if target != login:
        if target in records or accounts.exists(target) or os.path.lexists(f"{files.ROOT}/{target}"):
            raise policy.Problem(409, "Destination username or home path already exists")
        kick(login)
        db = accounts.account_db()
        db.rename_sam_account(db.getsampwnam(login), target)
        records[target] = records.pop(login)
        if record["role"] == "user":
            try:
                conn.rename(login, target)
            except NTSTATUSError:
                db.rename_sam_account(db.getsampwnam(target), login)
                raise
        accounts.save(records)
    if body.get("password") is not None:
        accounts.password(target, body["password"])
    if body.get("is_active") is not None:
        accounts.run("smbpasswd", "-e" if body["is_active"] else "-d", target)
    kick(target)
    return {"sid": record["sid"]}


def delete(body, records, conn):
    login = policy.username(body["username"])
    record = records.get(login)
    if record and record["role"] == "admin":
        raise policy.Problem(403, "The administrator cannot be deleted")
    if not record:
        return reconcile(conn, records)
    accounts.run("smbpasswd", "-d", login)
    kick(login)
    remaining = records.copy()
    del remaining[login]
    result = reconcile(conn, remaining, scrub=(record["sid"],))
    if os.path.lexists(f"{files.ROOT}/{login}"):
        archived = f"{login}__deleted"
        if os.path.lexists(f"{files.ROOT}/{archived}"):
            archived += f"_{record['uid']}"
        conn.rename(login, archived)
    accounts.run("smbpasswd", "-x", login)
    if accounts.exists(login):
        accounts.run("userdel", login)
    accounts.save(remaining)
    return result


def launch(body):
    identifier = body["job_id"]
    if identifier in TASKS:
        return TASKS[identifier]
    for key in list(TASKS):
        if TASKS[key]["status"] in ("done", "failed") and len(TASKS) >= 128:
            del TASKS[key]
    result = TASKS[identifier] = {"status": "queued", "progress": 0}

    def work():
        with LOCK:
            result["status"] = "running"
            try:
                result["result"] = reconcile(files.smb_connect(), accounts.load(), body.get("requests", ()),
                                             report=lambda progress: result.update(progress=progress))
                result.update(status="done", progress=100)
            except policy.Problem as error:
                result.update(status="failed", error=str(error))
            except Exception:
                LOG.exception("ACL job failed")
                result.update(status="failed", error="Samba could not complete the ACL job")

    threading.Thread(target=work, daemon=True).start()
    return result.copy()


def dispatch(route, body):
    if route == "/health":
        files.smb_connect().echo()
        return {"status": "ok", "uptime": int(time.monotonic() - STARTED)}
    if route == "/status":
        return {"sessions": sessions(), "disk": usage(files.ROOT), "uptime": int(time.monotonic() - STARTED)}
    if route == "/tree":
        return files.tree(policy.path(body["path"]))
    if route == "/permissions":
        descriptor = files.read_acl(files.smb_connect(), policy.path(body["path"]))
        mapping = {record["sid"]: login for login, record in accounts.load().items()}
        return {"owner": str(descriptor.owner_sid),
                "aces": [{"sid": sid, "username": mapping.get(sid, sid), "type": kind, "flags": flags,
                          "mask": f"0x{mask:08x}"} for sid, kind, flags, mask in files.descriptor_aces(descriptor)]}
    if route == "/validate":
        validate(body["requests"], accounts.load(), files.is_directory)
        return {}
    if route == "/job":
        return TASKS.get(body["job_id"], {"status": "missing"}).copy()
    if route == "/run-job":
        return launch(body)
    with LOCK:
        if route == "/kick":
            kick(policy.username(body["username"]))
            return {}
        records = accounts.load()
        conn = files.smb_connect()
        if route in ("/create", "/update", "/delete"):
            action = {"/create": create, "/update": update, "/delete": delete}[route]
            return action(body, records, conn)
        if route.startswith("/fs/"):
            return files.mutation(route.removeprefix("/fs/"), body, records, conn)
    raise policy.Problem(404, "RPC endpoint not found")


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, value):
        payload = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path != "/health" or self.client_address[0] != "127.0.0.1":
            self.respond(404, {})
            return
        try:
            self.respond(200, dispatch("/health", {}))
        except Exception:
            self.respond(503, {})

    def do_POST(self):
        if not hmac.compare_digest(self.headers.get("X-Internal-Token", "").encode(), TOKEN.encode()):
            self.respond(403, {"detail": "Forbidden"})
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= MAX_BODY:
                raise policy.Problem(413, "Request too large")
            data = json.loads(self.rfile.read(size))
            self.respond(200, dispatch(self.path, data))
        except policy.Problem as error:
            self.respond(error.status, {"detail": str(error)})
        except (KeyError, ValueError, TypeError):
            self.respond(422, {"detail": "Invalid RPC request"})
        except NTSTATUSError as error:
            status = {
                ntstatus.NT_STATUS_OBJECT_NAME_COLLISION: 409,
                ntstatus.NT_STATUS_DIRECTORY_NOT_EMPTY: 409,
                ntstatus.NT_STATUS_OBJECT_NAME_NOT_FOUND: 404,
                ntstatus.NT_STATUS_OBJECT_PATH_NOT_FOUND: 404,
                ntstatus.NT_STATUS_ACCESS_DENIED: 403,
            }.get(error.args[0], 502)
            self.respond(status, {"detail": f"SMB: {error.args[1]}"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            LOG.exception("RPC failed")
            self.respond(502, {"detail": "Samba operation failed"})

    def log_message(self, format, *args):
        return


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ThreadingHTTPServer(("0.0.0.0", 9001), Handler).serve_forever()
