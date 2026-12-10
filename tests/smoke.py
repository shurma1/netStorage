"""Run against a fresh loopback-bound installation on Linux with smbclient installed."""

import argparse
import hashlib
import io
import json
import re
import select
import socket
import socketserver
import ssl
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path

PASSWORD = "UserValidationPass11!"
COMPOSE = ("docker", "compose", "-f", "/opt/netstorage/docker-compose.yml")


def bundle(archive, directory):
    directory.mkdir()
    with zipfile.ZipFile(io.BytesIO(archive)) as files:
        names = {name for name in files.namelist() if name != "SHA256SUMS.txt"}
        checksums = {}
        for line in files.read("SHA256SUMS.txt").decode().splitlines():
            checksum, name = line.split()
            checksums[name] = checksum
        assert names == checksums.keys()
        for name in names:
            content = files.read(name)
            assert hashlib.sha256(content).hexdigest() == checksums[name], name
            if name in ("client.pem", "ca.crt"):
                (directory / name).write_bytes(content)
        expected = {
            "START-HERE-ru.txt", "autoinstall.cmd", "connectR.cmd",
            "ca.crt", "client.pem", "stunnel.conf", "rclone-v1.76.0-windows-amd64.zip",
            "stunnel-5.82-win64-installer.exe", "stunnel-5.82.tar.gz", "winfsp-2.2.26323.msi",
        }
        assert names - {"admin.p12"} == expected, names
        config = files.read("stunnel.conf")
        assert b"accept = 10.255.255.2:445" in config.splitlines()
        config_hash = hashlib.sha256(config).hexdigest()
        assert f"$templateHash = '{config_hash}'".encode() in files.read("autoinstall.cmd")
        return names


def tls_context(directory, certificate=True):
    context = ssl.create_default_context(cafile=directory / "ca.crt")
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    if certificate:
        context.load_cert_chain(directory / "client.pem")
    return context


class Client:
    def __init__(self, base, context):
        self.base = base
        self.csrf = None
        self.browser = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                  urllib.request.HTTPSHandler(context=context))

    def request(self, path, method="GET", body=None, status=200, raw=False):
        headers = {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if self.csrf is not None:
            headers["X-CSRF-Token"] = self.csrf
        request = urllib.request.Request(self.base + path, method=method, headers=headers,
                                         data=None if body is None else json.dumps(body).encode())
        try:
            response = self.browser.open(request, timeout=30)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            payload = response.read()
            assert response.status == status, (method, path, response.status, payload[:500])
            if raw or not payload:
                return payload
            return json.loads(payload)

    def api(self, path, *args, **kwargs):
        return self.request("/api/v1" + path, *args, **kwargs)

    def job(self, job):
        for _ in range(20):
            state = self.api(f"/jobs/{job['job_id']}?wait=1")
            if state["status"] in ("done", "failed"):
                assert state["status"] == "done", state
                assert state["progress"] == 100
                return
            time.sleep(0.25)
        raise AssertionError(f"Job timed out: {job}")


@contextmanager
def tunnel(remote, port, context):
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            try:
                with socket.create_connection((remote, port), timeout=5) as remote_socket:
                    with context.wrap_socket(remote_socket, server_hostname="netstorage-srv") as tls:
                        peers = (self.request, tls)
                        while True:
                            readable = [tls] if tls.pending() else select.select(peers, [], [], 10)[0]
                            if not readable:
                                continue
                            for source in readable:
                                data = source.recv(65536)
                                if not data:
                                    return
                                target = tls if source is self.request else self.request
                                target.sendall(data)
            except OSError:
                return

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()
            thread.join()


def smb(port, username, password, command):
    return subprocess.run(["smbclient", "//127.0.0.1/storage", "-p", str(port),
                           "-U", f"NETSTORAGE/{username}%{password}", "-c", command],
                          capture_output=True, text=True, timeout=15)


def has_session(admin, username):
    return any(session.get("username") == username for session in admin.api("/system/status")["sessions"])


@contextmanager
def live_session(admin, port, username):
    with subprocess.Popen(["smbclient", "//127.0.0.1/storage", "-p", str(port),
                           "-U", f"NETSTORAGE/{username}%{PASSWORD}"], stdin=subprocess.PIPE,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
        try:
            for _ in range(10):
                if has_session(admin, username):
                    break
                time.sleep(0.5)
            else:
                raise AssertionError(f"No live SMB session for {username}")
            yield
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)


def ok(result):
    assert result.returncode == 0 and "NT_STATUS_" not in result.stdout, (result.stdout, result.stderr)
    return result.stdout


def denied(result):
    output = result.stdout + result.stderr
    assert result.returncode != 0 or "NT_STATUS_" in output, output


def run(args, password, temporary):
    admin_dir = temporary / "admin"
    assert "admin.p12" in bundle(args.bundle.read_bytes(), admin_dir)
    base = f"https://{args.host}:{args.web}"
    try:
        Client(base, tls_context(admin_dir, certificate=False)).request("/", raw=True, status=400)
    except urllib.error.URLError as error:
        assert isinstance(error.reason, ssl.SSLError), error
    admin = Client(base, tls_context(admin_dir))
    admin.request("/", raw=True)
    admin.request("/internal/cert-check", status=404, raw=True)
    identity = admin.api("/auth/me")
    assert set(identity) == {"id", "username", "csrf"} and identity["username"] == args.login
    assert any(user["id"] == identity["id"] for user in admin.api("/users")["items"])
    admin.api("/auth/login", "POST", {}, status=404)
    admin.api("/auth/2fa/setup", "POST", {}, status=404)
    assert admin.api("/fs/reconcile", "POST", status=403)["detail"] == "Invalid CSRF token"
    admin.csrf = "invalid"
    assert admin.api("/fs/reconcile", "POST", status=403)["detail"] == "Invalid CSRF token"
    admin.csrf = identity["csrf"]
    print("HTTPS mTLS, certificate-only access and CSRF validation passed")

    for fields in ({"username": "valrenamedadmin"}, {"password": PASSWORD}, {"is_active": False}, {}):
        denied_update = admin.api(f"/users/{identity['id']}", "PATCH", fields, status=403)
        assert denied_update["detail"] == "The administrator cannot be edited"
    assert admin.api("/auth/me") == identity

    original_tree = admin.api("/fs/tree")
    alice = admin.api("/users", "POST", {"username": "valalice", "password": PASSWORD}, status=201)
    bob = admin.api("/users", "POST", {"username": "valbob", "password": PASSWORD}, status=201)
    assert admin.api("/fs/tree") == original_tree
    assert admin.api(f"/fs/grants?user={alice['id']}")["items"] == []
    assert admin.api("/users/by-username/valalice")["id"] == alice["id"]
    admin.api("/users/by-username/valali", status=404)
    alice_dir, bob_dir = temporary / "alice", temporary / "bob"
    for user, directory in ((alice, alice_dir), (bob, bob_dir)):
        user_bundle = admin.api(f"/users/{user['id']}/certificates/issue", "POST", {}, status=201, raw=True)
        if user == alice:
            path = f"/users/{user['id']}/certificates"
            previous = admin.api(path)[0]
            user_bundle = admin.api(f"{path}/{previous['id']}/reissue", "POST", {}, status=201, raw=True)
            current, revoked = admin.api(path)
            assert current["status"] == "active" and current["serial"] != previous["serial"]
            assert revoked["id"] == previous["id"] and revoked["status"] == "revoked"
            admin.api(f"{path}/{previous['id']}/reissue", "POST", {}, status=409)
        assert "admin.p12" not in bundle(user_bundle, directory)
    admin.api(f"/users/{alice['id']}/certificates/issue", "POST", {}, status=409)
    Client(base, tls_context(alice_dir)).request("/", raw=True, status=403)
    for folder in ("valalice", "valbob", "valbobby"):
        admin.api("/fs/mkdir", "POST", {"parent": "", "name": folder}, status=201)
    admin.api("/fs/mkdir", "POST", {"parent": "", "name": "Validation"}, status=201)
    admin.api("/fs/mkdir", "POST", {"parent": "Validation", "name": "Project"}, status=201)
    admin.api("/fs/mkdir", "POST", {"parent": "Validation/Project", "name": "Child"}, status=201)
    sample = temporary / "sample.txt"
    sample.write_text("test data")

    with (tunnel(args.host, args.tls, tls_context(admin_dir)) as admin_port,
          tunnel(args.host, args.tls, tls_context(alice_dir)) as alice_port,
          tunnel(args.host, args.tls, tls_context(bob_dir)) as bob_port,
          tunnel(args.host, args.tls, tls_context(alice_dir, certificate=False)) as no_cert):
        for _ in range(15):
            probe = smb(alice_port, alice["username"], PASSWORD, "ls")
            if probe.returncode == 0:
                break
            time.sleep(1)
        listing = ok(probe)
        assert all(folder not in listing for folder in ("valalice", "valbob", "valbobby", "Validation"))
        denied(smb(no_cert, alice["username"], PASSWORD, "ls"))
        ok(smb(admin_port, args.login, password, f"cd Validation/Project; put {sample} admin.txt"))
        ok(smb(admin_port, args.login, password, f"cd valbob; put {sample} retained.txt"))

        def grant_payload(user, path, mode):
            return {"changes": [{"user_id": user["id"], "path": path, "access": mode}]}

        def listed_access(parent, name):
            query = urllib.parse.urlencode({"path": parent, "include_access": "true"})
            entry = next(item for item in admin.api(f"/fs/tree?{query}") if item["name"] == name)
            return {item["username"]: (item["access"], item["direct_access"]) for item in entry["access"]}

        assert "valalice" not in listed_access("", "valalice")
        admin.api("/fs/permissions/apply", "POST", grant_payload(alice, "", "rw"), status=403)
        admin.job(admin.api("/fs/permissions/apply", "POST", grant_payload(alice, "valbob", "ro"), status=202))
        assert listed_access("", "valbob")["valalice"] == ("ro", "ro")
        admin.api("/fs/permissions/apply", "POST", grant_payload(alice, "Validation/Project/admin.txt", "rw"), status=422)
        admin.job(admin.api("/fs/permissions/apply", "POST", grant_payload(alice, "Validation/Project", "rw"), status=202))
        assert "valalice" not in listed_access("", "Validation")
        assert listed_access("Validation", "Project")["valalice"] == ("rw", "rw")
        assert listed_access("Validation/Project", "Child")["valalice"] == ("rw", None)
        ok(smb(alice_port, alice["username"], PASSWORD, f"cd Validation/Project/Child; put {sample} alice.txt"))
        permissions = admin.api("/fs/permissions?path=Validation/Project/Child/alice.txt")
        inherited = [entry for entry in permissions["aces"] if entry["username"] == alice["username"]]
        assert inherited and all(entry["flags"] & 16 for entry in inherited), permissions
        child = "Validation/Project/Child"
        admin.job(admin.api("/fs/permissions/apply", "POST", {
            "changes": [{"user_id": alice["id"], "path": child, "access": "ro", "override": True}],
        }, status=202))
        assert listed_access("Validation/Project", "Child")["valalice"] == ("ro", "ro")
        ok(smb(alice_port, alice["username"], PASSWORD, f"cd {child}; ls"))
        received = temporary / "received.txt"
        ok(smb(alice_port, alice["username"], PASSWORD, f"cd {child}; get alice.txt {received}"))
        assert received.read_bytes() == sample.read_bytes()
        denied(smb(alice_port, alice["username"], PASSWORD, f"cd {child}; put {sample} denied.txt"))
        admin.job(admin.api("/fs/permissions/apply", "POST", grant_payload(alice, child, "none"), status=202))
        denied(smb(alice_port, alice["username"], PASSWORD, f"cd {child}; ls"))
        assert listed_access("Validation", "Project")["valalice"] == ("rw", "rw")
        admin.job(admin.api("/fs/permissions/apply", "POST", {"deletes": [{"user_id": alice["id"], "path": child}]}, status=202))
        assert listed_access("Validation/Project", "Child")["valalice"] == ("rw", None)
        admin.job(admin.api("/fs/permissions/apply", "POST", grant_payload(alice, child, "none"), status=202))
        admin.job(admin.api("/fs/permissions/apply-recursive", "POST",
                            grant_payload(alice, "Validation/Project", "ro"), status=202))
        assert listed_access("Validation/Project", "Child")["valalice"] == ("ro", None)
        ok(smb(alice_port, alice["username"], PASSWORD, f"cd {child}; get alice.txt {received}"))
        denied(smb(alice_port, alice["username"], PASSWORD, f"cd {child}; put {sample} denied.txt"))
        attempt = subprocess.run([*COMPOSE, "exec", "-T", "samba", "smbcacls", "//127.0.0.1/storage",
                                  "Validation/Project/Child/alice.txt", "-U", f"{alice['username']}%{PASSWORD}",
                                  "--add=ACL:S-1-1-0:ALLOWED/0/FULL"], capture_output=True, text=True, timeout=10)
        denied(attempt)
        admin.job(admin.api("/fs/permissions/apply", "POST",
                            grant_payload(bob, "Validation/Project/admin.txt", "ro"), status=202))
        listing = ok(smb(bob_port, bob["username"], PASSWORD, "cd Validation/Project; ls"))
        assert "admin.txt" in listing and "Child" not in listing
        denied(smb(bob_port, bob["username"], PASSWORD, f"cd Validation/Project; put {sample} admin.txt"))
        admin.job(admin.api("/fs/permissions/apply", "POST", {
            "deletes": [{"user_id": alice["id"], "path": "Validation/Project"}],
        }, status=202))
        assert "valalice" not in listed_access("Validation", "Project")
        denied(smb(alice_port, alice["username"], PASSWORD, "cd Validation/Project; ls"))
        ok(smb(bob_port, bob["username"], PASSWORD, "cd Validation/Project; ls"))
        print("TLS allowlist, manual directory access, inherited ACLs and grant revocation passed")

        result = admin.api(f"/users/{bob['id']}", "PATCH", {"username": "valbobby"})
        admin.job(result)
        denied(smb(bob_port, bob["username"], PASSWORD, "ls"))
        ok(smb(bob_port, "valbobby", PASSWORD, "cd Validation/Project; ls"))
        assert any(entry["name"] == "retained.txt" for entry in admin.api("/fs/tree?path=valbob"))
        admin.api(f"/users/{alice['id']}", "PATCH", {"is_active": False})
        denied(smb(alice_port, alice["username"], PASSWORD, "ls"))
        admin.api(f"/users/{alice['id']}", "PATCH", {"is_active": True})
        for _ in range(12):
            probe = smb(alice_port, alice["username"], PASSWORD, "ls")
            if probe.returncode == 0:
                break
            time.sleep(1)
        ok(probe)

        cert = admin.api(f"/users/{bob['id']}/certificates")[0]
        with live_session(admin, bob_port, "valbobby"):
            admin.api(f"/certificates/{cert['id']}/revoke", "POST", {})
            for _ in range(10):
                if not has_session(admin, "valbobby"):
                    break
                time.sleep(0.5)
            else:
                raise AssertionError("Certificate revocation left an active SMB session")
        for _ in range(12):
            probe = smb(bob_port, "valbobby", PASSWORD, "ls")
            if probe.returncode != 0:
                break
            time.sleep(1)
        denied(probe)
        admin.api(f"/users/{bob['id']}/certificates/issue", "POST", {}, status=201, raw=True)
        admin.api(f"/users/{bob['id']}", "DELETE")
        assert any(entry["name"] == "retained.txt" for entry in admin.api("/fs/tree?path=valbob"))
        assert any(entry["name"] == "valbobby" for entry in admin.api("/fs/tree"))
        reused_login = admin.api("/users", "POST", {"username": "valbobby", "password": PASSWORD}, status=201)
        assert reused_login["uid"] > bob["uid"]
        state = admin.api("/system/status")
        assert all(service["status"] == "ok" for service in state["services"].values()), state["services"]
        assert state["disks"]["storage"]["total"] > 9 * 2 ** 30
        assert admin.api("/audit?limit=5")
        print("Account rename, suspension, certificate revoke and reissue, UID allocation, status and audit passed")
        print("Certificate revocation closed a live SMB session")

        sid = subprocess.check_output([*COMPOSE, "exec", "-T", "samba", "net", "getlocalsid"], text=True)
        subprocess.run([*COMPOSE, "up", "-d", "--force-recreate", "--wait", "--wait-timeout", "60", "samba"],
                       check=True, capture_output=True, timeout=70)
        after = subprocess.check_output([*COMPOSE, "exec", "-T", "samba", "net", "getlocalsid"], text=True)
        assert sid == after, (sid, after)
        ok(smb(alice_port, alice["username"], PASSWORD, "ls"))
        print("Samba SID, login and SMB tunneling survived container recreation")


if __name__ == "__main__":
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--web", type=int, default=18443)
    parser.add_argument("--tls", type=int, default=18445)
    parser.add_argument("--login", default="nsadmin")
    arguments = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="netstorage-smoke-") as directory:
        run(arguments, sys.stdin.readline().rstrip("\r\n"), Path(directory))
