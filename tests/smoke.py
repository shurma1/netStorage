"""Run against a fresh NetStorage installation with smbclient and Docker Compose available."""

import argparse
import json
import socket
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PASSWORD = "UserValidationPass11!"
COMPOSE = ("docker", "compose")


def tls_context(args, certificate=True):
    context = ssl.create_default_context(cafile=args.ca)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    if certificate:
        context.load_cert_chain(args.client_cert, args.client_key)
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


def smb(host, username, password, command, *options):
    return subprocess.run(["smbclient", f"//{host}/storage", "-p", "445",
                           "-U", f"NETSTORAGE/{username}%{password}", *options, "-c", command],
                          capture_output=True, text=True, timeout=15)


def check_smb_port(host, allowed):
    try:
        with socket.create_connection((host, 445), timeout=3):
            assert allowed, "TCP 445 accepted a connection from a blocked address"
    except OSError:
        assert not allowed, "TCP 445 refused an allowlisted address"


def ok(result):
    output = result.stdout + result.stderr
    assert result.returncode == 0 and "NT_STATUS_" not in output, output
    return result.stdout


def denied(result):
    output = result.stdout + result.stderr
    assert result.returncode != 0 or "NT_STATUS_" in output, output


def check_mtls(args, base):
    try:
        Client(base, tls_context(args, certificate=False)).request("/", raw=True, status=400)
    except urllib.error.URLError as error:
        assert isinstance(error.reason, ssl.SSLError), error
    if args.other_client_cert:
        wrong_certificate = tls_context(args, certificate=False)
        wrong_certificate.load_cert_chain(args.other_client_cert, args.other_client_key)
        Client(base, wrong_certificate).request("/", raw=True, status=403)


def run(args, password, temporary):
    testparm = [
        *COMPOSE, "exec", "-T", "samba", "testparm", "-s",
        "--section-name=storage",
    ]
    for parameter, expected in (("csc policy", "disable"), ("server smb encrypt", "required")):
        actual = subprocess.check_output([*testparm, f"--parameter-name={parameter}"],
                                         text=True, stderr=subprocess.PIPE, timeout=10).strip()
        assert actual == expected, (parameter, actual)

    admin = Client(f"https://{args.host}:{args.web}", tls_context(args))
    vpn = Client(f"https://{args.host}:{args.vpn}", tls_context(args))
    for client in (admin, vpn):
        check_mtls(args, client.base)
        client.request("/internal/cert-check", status=404, raw=True)
    admin.request("/", raw=True)
    assert b"wg-easy" in vpn.request("/", raw=True).lower()
    Client(f"http://{args.host}:{args.vpn}", tls_context(args, certificate=False)).request("/", status=400, raw=True)
    listeners = subprocess.check_output(
        [*COMPOSE, "exec", "-T", "wg-easy", "netstat", "-lnt"], text=True, timeout=10,
    )
    assert not any(line.split()[3].endswith(":51821") for line in listeners.splitlines()
                   if line.startswith("tcp")), listeners
    interfaces = subprocess.check_output(
        [*COMPOSE, "exec", "-T", "wg-easy", "awg", "show", "interfaces"], text=True, timeout=10,
    )
    assert interfaces.strip(), "No AmneziaWG interface"
    identity = admin.api("/auth/me")
    assert set(identity) == {"id", "username", "csrf"} and identity["username"] == args.login
    assert any(user["id"] == identity["id"] for user in admin.api("/users")["items"])
    admin.api("/auth/login", "POST", {}, status=404)
    admin.api("/auth/2fa/setup", "POST", {}, status=404)
    assert admin.api("/settings/network", "PATCH", {"allowed_ips": []}, status=403)["detail"] == "Invalid CSRF token"
    admin.csrf = "invalid"
    assert admin.api("/settings/network", "PATCH", {"allowed_ips": []}, status=403)["detail"] == "Invalid CSRF token"
    admin.csrf = identity["csrf"]
    print("NetStorage and wg-easy mTLS, AmneziaWG interface and NetStorage CSRF validation passed")

    path = "/settings/network"
    network = admin.api(path)
    client_ip = args.smb_client_ip or network["client_ip"]
    assert client_ip and network["admin_ip"]
    assert admin.api(path, "PATCH", {"allowed_ips": []})["allowed_ips"] == []
    check_smb_port(args.host, allowed=False)
    admin.api(path, "PATCH", {"allowed_ips": [client_ip, "192.0.2.0/24"]}, status=422)
    assert admin.api(path)["allowed_ips"] == []
    assert admin.api(path, "PATCH", {"allowed_ips": [client_ip, client_ip]})["allowed_ips"] == [client_ip]
    check_smb_port(args.host, allowed=True)
    ok(smb(args.host, args.login, password, "ls", "--client-protection=encrypt"))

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
    admin.api(f"/users/{alice['id']}/certificates/issue", "POST", {}, status=404)
    for folder in ("valalice", "valbob", "valbobby"):
        admin.api("/fs/mkdir", "POST", {"parent": "", "name": folder}, status=201)
    admin.api("/fs/mkdir", "POST", {"parent": "", "name": "Validation"}, status=201)
    admin.api("/fs/mkdir", "POST", {"parent": "Validation", "name": "Project"}, status=201)
    admin.api("/fs/mkdir", "POST", {"parent": "Validation/Project", "name": "Child"}, status=201)
    sample = temporary / "sample.txt"
    sample.write_text("test data")

    for _ in range(15):
        probe = smb(args.host, alice["username"], PASSWORD, "ls")
        if probe.returncode == 0:
            break
        time.sleep(1)
    listing = ok(probe)
    assert all(folder not in listing for folder in ("valalice", "valbob", "valbobby", "Validation"))
    ok(smb(args.host, args.login, password, f"cd Validation/Project; put {sample} admin.txt"))
    ok(smb(args.host, args.login, password, f"cd valbob; put {sample} retained.txt"))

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
    child = "Validation/Project/Child"
    fitting_name = "я" * 125 + "a.txt"
    oversized_name = "ю" * 126 + ".txt"
    ok(smb(args.host, alice["username"], PASSWORD, f'cd {child}; put {sample} "{fitting_name}"'))
    rejected = smb(args.host, alice["username"], PASSWORD, f'cd {child}; put {sample} "{oversized_name}"')
    output = rejected.stdout + rejected.stderr
    assert rejected.returncode != 0, output
    assert "NT_STATUS_OBJECT_NAME_INVALID" in output or "NT_STATUS_NAME_TOO_LONG" in output, output
    entries = admin.api(f"/fs/tree?path={child}")
    assert [(entry["name"], entry["size"]) for entry in entries] == [(fitting_name, sample.stat().st_size)], entries

    ok(smb(args.host, alice["username"], PASSWORD, f"cd {child}; put {sample} alice.txt"))
    permissions = admin.api("/fs/permissions?path=Validation/Project/Child/alice.txt")
    inherited = [entry for entry in permissions["aces"] if entry["username"] == alice["username"]]
    assert inherited and all(entry["flags"] & 16 for entry in inherited), permissions
    admin.job(admin.api("/fs/permissions/apply", "POST", {
        "changes": [{"user_id": alice["id"], "path": child, "access": "ro", "override": True}],
    }, status=202))
    assert listed_access("Validation/Project", "Child")["valalice"] == ("ro", "ro")
    ok(smb(args.host, alice["username"], PASSWORD, f"cd {child}; ls"))
    received = temporary / "received.txt"
    ok(smb(args.host, alice["username"], PASSWORD, f"cd {child}; get alice.txt {received}"))
    assert received.read_bytes() == sample.read_bytes()
    denied(smb(args.host, alice["username"], PASSWORD, f"cd {child}; put {sample} denied.txt"))
    admin.job(admin.api("/fs/permissions/apply", "POST", grant_payload(alice, child, "none"), status=202))
    denied(smb(args.host, alice["username"], PASSWORD, f"cd {child}; ls"))
    assert listed_access("Validation", "Project")["valalice"] == ("rw", "rw")
    admin.job(admin.api("/fs/permissions/apply", "POST", {"deletes": [{"user_id": alice["id"], "path": child}]}, status=202))
    assert listed_access("Validation/Project", "Child")["valalice"] == ("rw", None)
    admin.job(admin.api("/fs/permissions/apply", "POST", grant_payload(alice, child, "none"), status=202))
    admin.job(admin.api("/fs/permissions/apply-recursive", "POST",
                        grant_payload(alice, "Validation/Project", "ro"), status=202))
    assert listed_access("Validation/Project", "Child")["valalice"] == ("ro", None)
    ok(smb(args.host, alice["username"], PASSWORD, f"cd {child}; get alice.txt {received}"))
    denied(smb(args.host, alice["username"], PASSWORD, f"cd {child}; put {sample} denied.txt"))
    attempt = subprocess.run([*COMPOSE, "exec", "-T", "samba", "smbcacls", "//127.0.0.1/storage",
                              "Validation/Project/Child/alice.txt", "-U", f"{alice['username']}%{PASSWORD}",
                              "--add=ACL:S-1-1-0:ALLOWED/0/FULL"], capture_output=True, text=True, timeout=10)
    denied(attempt)
    admin.job(admin.api("/fs/permissions/apply", "POST",
                        grant_payload(bob, "Validation/Project/admin.txt", "ro"), status=202))
    listing = ok(smb(args.host, bob["username"], PASSWORD, "cd Validation/Project; ls"))
    assert "admin.txt" in listing and "Child" not in listing
    denied(smb(args.host, bob["username"], PASSWORD, f"cd Validation/Project; put {sample} admin.txt"))
    admin.job(admin.api("/fs/permissions/apply", "POST", {
        "deletes": [{"user_id": alice["id"], "path": "Validation/Project"}],
    }, status=202))
    assert "valalice" not in listed_access("Validation", "Project")
    denied(smb(args.host, alice["username"], PASSWORD, "cd Validation/Project; ls"))
    ok(smb(args.host, bob["username"], PASSWORD, "cd Validation/Project; ls"))
    print("Direct SMB, manual directory access, inherited ACLs and grant revocation passed")

    result = admin.api(f"/users/{bob['id']}", "PATCH", {"username": "valbobby"})
    admin.job(result)
    denied(smb(args.host, bob["username"], PASSWORD, "ls"))
    ok(smb(args.host, "valbobby", PASSWORD, "cd Validation/Project; ls"))
    assert any(entry["name"] == "retained.txt" for entry in admin.api("/fs/tree?path=valbob"))
    admin.api(f"/users/{alice['id']}", "PATCH", {"is_active": False})
    denied(smb(args.host, alice["username"], PASSWORD, "ls"))
    admin.api(f"/users/{alice['id']}", "PATCH", {"is_active": True})
    for _ in range(12):
        probe = smb(args.host, alice["username"], PASSWORD, "ls")
        if probe.returncode == 0:
            break
        time.sleep(1)
    ok(probe)

    admin.api(path, "PATCH", {"allowed_ips": []})
    check_smb_port(args.host, allowed=False)
    admin.api(path, "PATCH", {"allowed_ips": [client_ip]})
    check_smb_port(args.host, allowed=True)
    ok(smb(args.host, "valbobby", PASSWORD, "ls"))
    admin.api(f"/users/{bob['id']}", "DELETE")
    assert any(entry["name"] == "retained.txt" for entry in admin.api("/fs/tree?path=valbob"))
    assert any(entry["name"] == "valbobby" for entry in admin.api("/fs/tree"))
    reused_login = admin.api("/users", "POST", {"username": "valbobby", "password": PASSWORD}, status=201)
    assert reused_login["uid"] > bob["uid"]
    state = admin.api("/system/status")
    assert all(service["status"] == "ok" for service in state["services"].values()), state["services"]
    assert state["disks"]["storage"]["total"] > 9 * 2 ** 30
    assert admin.api("/audit?limit=5")
    print("Account rename, suspension, UID allocation, status and audit passed")

    sid = subprocess.check_output([*COMPOSE, "exec", "-T", "samba", "net", "getlocalsid"], text=True)
    subprocess.run([*COMPOSE, "up", "-d", "--force-recreate", "--wait", "--wait-timeout", "60", "samba"],
                   check=True, capture_output=True, timeout=70)
    after = subprocess.check_output([*COMPOSE, "exec", "-T", "samba", "net", "getlocalsid"], text=True)
    assert sid == after, (sid, after)
    ok(smb(args.host, alice["username"], PASSWORD, "ls"))
    assert admin.api(path)["allowed_ips"] == [client_ip]
    check_smb_port(args.host, allowed=True)
    admin.api(path, "PATCH", {"allowed_ips": network["allowed_ips"]})
    print("Samba SID, login and TCP allowlist survived container recreation")


if __name__ == "__main__":
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ca", type=Path, required=True)
    parser.add_argument("--client-cert", type=Path, required=True)
    parser.add_argument("--client-key", type=Path)
    parser.add_argument("--other-client-cert", type=Path)
    parser.add_argument("--other-client-key", type=Path)
    parser.add_argument("--smb-client-ip")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--web", type=int, default=18443)
    parser.add_argument("--vpn", type=int, default=2053)
    parser.add_argument("--login", default="nsadmin")
    arguments = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="netstorage-smoke-") as directory:
        run(arguments, sys.stdin.readline().rstrip("\r\n"), Path(directory))
