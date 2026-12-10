import argparse
import getpass
import re
import sys

from auth import certificate_fingerprint
from db import audit, connection, initialize
from main import provision


def main():
    parser = argparse.ArgumentParser(description="Manage NetStorage from the server")
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("bootstrap", "set-admin-certificate"):
        command = commands.add_parser(action)
        command.add_argument("username")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", args.username) or args.username in {
        "root", "nobody", "netstorage", "netstorage-svc",
    }:
        parser.error("Provide a valid, non-reserved username")

    initialize()
    if args.command == "bootstrap":
        password = (getpass.getpass("Administrator SMB password: ") if sys.stdin.isatty()
                    else sys.stdin.readline().rstrip("\r\n"))
        if not 15 <= len(password) <= 128 or any(char in password for char in "\x00\r\n"):
            parser.error("Provide an administrator SMB password of 15 to 128 characters without line breaks")
        provision(args.username, password, "admin")
        return

    try:
        fingerprint = certificate_fingerprint(sys.stdin.read())
    except ValueError:
        parser.error("Provide the public administrator certificate in PEM format on standard input")
    with connection() as db:
        user = db.execute("""SELECT id FROM users WHERE username=? AND role='admin' AND is_active=1
                             AND provisioned=1 AND deleted_at IS NULL""", (args.username,)).fetchone()
        if not user:
            parser.error("Active administrator not found")
        db.execute("""INSERT INTO admin_certificate(user_id, fingerprint_sha256) VALUES (?, ?)
                      ON CONFLICT(user_id) DO UPDATE SET fingerprint_sha256=excluded.fingerprint_sha256""",
                   (user["id"], fingerprint))
        audit(db, "server", "admin.certificate.set", args.username, {"fingerprint_sha256": fingerprint})


if __name__ == "__main__":
    main()
