import grp
import json
import os
import pwd
import subprocess
from pathlib import Path

from samba.samba3 import param, passdb

from policy import Problem, username

STATE = Path("/var/lib/netstorage-users/accounts.json")


def run(*args, input=None, check=True):
    return subprocess.run(args, input=input, text=True, capture_output=True, check=check, timeout=30)


def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save(accounts):
    temporary = STATE.with_suffix(".tmp")
    with temporary.open("w") as handle:
        os.chmod(temporary, 0o600)
        json.dump(accounts, handle, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(STATE)


def exists(login):
    try:
        return pwd.getpwnam(login)
    except KeyError:
        return None


def unix_account(login, uid):
    existing = exists(login)
    if existing is None:
        run("useradd", "-M", "-N", "-u", str(uid), "-g", "netstorage_users",
            "-s", "/usr/sbin/nologin", login)
    elif existing.pw_uid != uid or existing.pw_gid != grp.getgrnam("netstorage_users").gr_gid:
        raise Problem(409, "Username or UID is already reserved")


def account_db():
    context = param.get_context()
    context.load("/etc/samba/smb.conf")
    return passdb.PDB("tdbsam")


def sid(login):
    return str(account_db().getsampwnam(login).user_sid)


def password(login, value):
    if not isinstance(value, str) or not 15 <= len(value) <= 128 or any(c in value for c in "\x00\r\n"):
        raise Problem(422, "Password must contain 15 to 128 characters without line breaks")
    run("smbpasswd", "-s", "-a", login, input=f"{value}\n{value}\n")


if __name__ == "__main__":
    for login, record in load().items():
        unix_account(username(login), int(record["uid"]))
