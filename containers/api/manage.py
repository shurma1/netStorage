import argparse
import getpass
import os
import sys

import pki
from db import audit, connection, initialize, now
from main import provision


def main():
    parser = argparse.ArgumentParser(description="Manage NetStorage from the server")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-pki")
    commands.add_parser("renew-server")
    commands.add_parser("check-bundle")
    for action in ("bootstrap", "reset-2fa", "issue-admin"):
        command = commands.add_parser(action)
        command.add_argument("username")
    args = parser.parse_args()
    if args.command == "check-bundle":
        pki.windows_files()
        return
    if args.command == "init-pki":
        pki.initialize(os.environ["SERVER_IP"])
        initialize()
        return
    if args.command == "renew-server":
        pki.server_certificate(os.environ["SERVER_IP"])
        return
    initialize()
    if args.command == "bootstrap":
        password = sys.stdin.readline().rstrip("\r\n")
        if not 15 <= len(password) <= 128:
            parser.error("Provide the administrator password on standard input")
        user = provision(args.username, password, "admin")
    else:
        with connection() as db:
            user = db.execute("""SELECT * FROM users WHERE username=? AND role='admin' AND is_active=1
                                 AND provisioned=1 AND deleted_at IS NULL""", (args.username,)).fetchone()
            if not user:
                parser.error("Active administrator not found")
            if args.command == "reset-2fa":
                db.execute("""UPDATE users SET totp_secret_enc=NULL, totp_enabled=0, totp_last_step=-1,
                              failed_logins=0, locked_until=0, version=version+1 WHERE id=?""", (user["id"],))
                db.execute("DELETE FROM recovery_codes WHERE user_id=?", (user["id"],))
                audit(db, "server", "auth.reset_2fa", user["username"])
                return
    p12_password = (sys.stdin.readline().rstrip("\r\n") if not sys.stdin.isatty()
                    else getpass.getpass("PKCS#12 password: "))
    if len(p12_password) < 12:
        parser.error("Provide a PKCS#12 password with at least 12 characters")
    with connection() as db:
        pki.expire(db)
        if args.command == "issue-admin":
            db.execute("""UPDATE certificates SET status='revoked', revoked_at=?, kick_pending=1
                          WHERE user_id=? AND status IN ('active', 'suspended')""", (now(), user["id"]))
        elif db.execute("SELECT id FROM certificates WHERE user_id=? AND status='active'", (user["id"],)).fetchone():
            parser.error("Administrator certificate already exists. Use issue-admin to replace it.")
    with connection() as db:
        pki.synchronize_allowlist(db)
    serial, archive, _ = pki.issue(user, p12_password)
    with connection() as db:
        audit(db, "server", "cert.issue", serial, {"username": user["username"]})
    sys.stdout.buffer.write(archive)
    print(f"Certificate serial: {serial}", file=sys.stderr)


if __name__ == "__main__":
    main()
