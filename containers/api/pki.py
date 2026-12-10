import hashlib
import io
import ipaddress
import os
import secrets
import sqlite3
import tempfile
import threading
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from db import audit, connection, now

PKI = Path(os.getenv("PKI_DIR", "/pki"))
WINDOWS = Path(os.getenv("WINDOWS_DIR", "/client-windows"))
WINDOWS_SCRIPTS = ("autoinstall.cmd", "connectR.cmd", "START-HERE-ru.txt")
WINDOWS_DEPENDENCIES = {
    "rclone-v1.76.0-windows-amd64.zip",
    "stunnel-5.82-win64-installer.exe",
    "stunnel-5.82.tar.gz",
    "winfsp-2.2.26323.msi",
}
STUNNEL_HASH_PLACEHOLDER = b"@STUNNEL_CONFIG_SHA256@"
SERVER_NAME = "netstorage-srv"
LOCK = threading.RLock()


class CertificateChanged(Exception):
    pass


def atomic(path, value, mode=0o644):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".new-")
    try:
        with os.fdopen(fd, "wb") as handle:
            os.fchmod(handle.fileno(), mode)
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def pem(cert):
    return cert.public_bytes(serialization.Encoding.PEM)


def key_bytes(key):
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


def subject(common_name):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def base(name, public_key, issuer, days):
    date = datetime.now(timezone.utc)
    return (x509.CertificateBuilder().subject_name(name).public_key(public_key).issuer_name(issuer)
            .serial_number(x509.random_serial_number()).not_valid_before(date - timedelta(minutes=5))
            .not_valid_after(date + timedelta(days=days))
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False))


def ca_material():
    cert = x509.load_pem_x509_certificate((PKI / "ca/ca.crt").read_bytes())
    key = serialization.load_pem_private_key((PKI / "ca/ca.key").read_bytes(), password=None)
    return cert, key


def issue_leaf(ca, ca_key, name, key, eku, days, san=None):
    builder = (base(name, key.public_key(), ca.subject, days)
               .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
               .add_extension(x509.ExtendedKeyUsage([eku]), critical=False)
               .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, None, None),
                              critical=True)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False))
    if san is not None:
        builder = builder.add_extension(x509.SubjectAlternativeName(san), critical=False)
    return builder.sign(ca_key, hashes.SHA256())


def server_certificate(ip):
    ip = ipaddress.ip_address(ip)
    ca, ca_key = ca_material()
    key = ec.generate_private_key(ec.SECP256R1())
    cert = issue_leaf(ca, ca_key, subject(SERVER_NAME), key, ExtendedKeyUsageOID.SERVER_AUTH, 5 * 365,
                      [x509.DNSName(SERVER_NAME), x509.IPAddress(ip)])
    atomic(PKI / "server/server.pem", pem(cert) + key_bytes(key), 0o600)
    atomic(PKI / "server/server.crt", pem(cert))


def initialize(ip):
    for directory in ("ca", "server", "issued", "allowed"):
        (PKI / directory).mkdir(exist_ok=True)
    ca_key, ca_cert = PKI / "ca/ca.key", PKI / "ca/ca.crt"
    if ca_key.exists() and not ca_cert.exists():
        key = serialization.load_pem_private_key(ca_key.read_bytes(), password=None)
    elif not ca_key.exists() and not ca_cert.exists():
        key = rsa.generate_private_key(public_exponent=65537, key_size=4096)
        atomic(ca_key, key_bytes(key), 0o600)
    else:
        ca_material()
        key = None
    if key:
        name = subject("NetStorage Root CA")
        cert = (base(name, key.public_key(), name, 10 * 365)
                .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, None, None), critical=True)
                .sign(key, hashes.SHA256()))
        atomic(ca_cert, pem(cert))
    if not (PKI / "server/server.pem").exists() or not (PKI / "server/server.crt").exists():
        server_certificate(ip)


def windows_files():
    files = {name: (WINDOWS / name).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
             for name in WINDOWS_SCRIPTS}
    if files["autoinstall.cmd"].count(STUNNEL_HASH_PLACEHOLDER) != 1:
        raise ValueError("The Windows installer must contain one stunnel configuration checksum placeholder")
    if (WINDOWS / "stunnel-client.conf.tpl").read_text().count("@ENDPOINT@") != 1:
        raise ValueError("The stunnel configuration must contain one server endpoint placeholder")
    staging = WINDOWS / "binstaging"
    for line in (staging / "SHA256SUMS.txt").read_text().splitlines():
        checksum, name = line.split()
        if name not in WINDOWS_DEPENDENCIES or name in files:
            raise ValueError("Invalid installer name")
        content = (staging / name).read_bytes()
        if hashlib.sha256(content).hexdigest() != checksum:
            raise ValueError(f"Corrupt Windows installer: {name}")
        files[name] = content
    if not WINDOWS_DEPENDENCIES.issubset(files):
        raise ValueError("Windows installers are missing")
    return files


def client_zip(content, endpoint, port, cert, key, ca, p12_password=None):
    server = ipaddress.ip_address(endpoint)
    host = f"[{server}]" if server.version == 6 else str(server)
    template = (WINDOWS / "stunnel-client.conf.tpl").read_text()
    config = template.replace("@ENDPOINT@", f"{host}:{int(port)}").encode()
    config_hash = hashlib.sha256(config).hexdigest().encode("ascii")
    content = content.copy()
    content["stunnel.conf"] = config
    content["autoinstall.cmd"] = content["autoinstall.cmd"].replace(STUNNEL_HASH_PLACEHOLDER, config_hash)
    content["client.pem"] = pem(cert) + key_bytes(key)
    content["ca.crt"] = pem(ca)
    if p12_password:
        content["admin.p12"] = pkcs12.serialize_key_and_certificates(
            b"NetStorage Admin", key, cert, [ca],
            serialization.BestAvailableEncryption(p12_password.encode()))
    checksum = []
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, value in sorted(content.items()):
            if isinstance(value, str):
                value = value.encode()
            archive.writestr(name, value)
            checksum.append(f"{hashlib.sha256(value).hexdigest()}  {name}\r\n")
        archive.writestr("SHA256SUMS.txt", "".join(checksum))
    return output.getvalue()


def synchronize_allowlist(db):
    allowed = PKI / "allowed"
    active = {row["serial"] for row in db.execute(
        """SELECT c.serial FROM certificates c JOIN users u ON u.id=c.user_id
           WHERE c.status='active' AND c.expires_at>? AND u.is_active=1 AND u.deleted_at IS NULL""", (now(),))}
    existing = {path.stem for path in allowed.glob("*.pem")}
    for serial in existing - active:
        (allowed / f"{serial}.pem").unlink(missing_ok=True)
    for serial in active - existing:
        atomic(allowed / f"{serial}.pem", (PKI / f"issued/{serial}.pem").read_bytes())


def issue(user, p12_password=None, *, replaces=None, actor=None, ip=""):
    with LOCK:
        ca, ca_key = ca_material()
        key = ec.generate_private_key(ec.SECP256R1())
        csr = (x509.CertificateSigningRequestBuilder().subject_name(subject(f"user:{user['uid']}:{user['username']}"))
               .sign(key, hashes.SHA256()))
        if not csr.is_signature_valid:
            raise ValueError("Invalid CSR")
        cert = issue_leaf(ca, ca_key, csr.subject, key, ExtendedKeyUsageOID.CLIENT_AUTH, 365)
        password = p12_password or (secrets.token_urlsafe(18) if user["role"] == "admin" else None)
        archive = client_zip(windows_files(), os.environ["SERVER_IP"], os.environ["STUNNEL_PORT"],
                             cert, key, ca, password)
        serial = f"{cert.serial_number:X}"
        path = PKI / f"issued/{serial}.pem"
        written = False
        try:
            with connection() as db:
                previous = None
                if replaces is not None:
                    previous = db.execute("""UPDATE certificates SET status='revoked', revoked_at=?, kick_pending=1
                                             WHERE id=? AND user_id=? AND status IN ('active', 'suspended')
                                             RETURNING serial""", (now(), replaces, user["id"])).fetchone()
                    if not previous:
                        raise CertificateChanged
                db.execute("""INSERT INTO certificates(user_id, serial, fingerprint_sha256, status, issued_at, expires_at)
                              VALUES (?, ?, ?, 'active', ?, ?)""",
                           (user["id"], serial, cert.fingerprint(hashes.SHA256()).hex(),
                            now(), int(cert.not_valid_after_utc.timestamp())))
                if actor is not None:
                    if previous:
                        audit(db, actor, "cert.revoke", previous["serial"], ip=ip)
                    audit(db, actor, "cert.issue", serial, {"username": user["username"]}, ip)
                atomic(path, pem(cert))
                written = True
                synchronize_allowlist(db)
        except (OSError, sqlite3.Error):
            if written:
                path.unlink(missing_ok=True)
                with connection() as db:
                    synchronize_allowlist(db)
            raise
        return serial, archive, password


def expire(db):
    return db.execute("""UPDATE certificates SET status='expired', kick_pending=1
                         WHERE status IN ('active', 'suspended') AND expires_at<=?""", (now(),)).rowcount


def expiry():
    result = {}
    for kind, location in (("ca", "ca/ca.crt"), ("server", "server/server.crt")):
        cert = x509.load_pem_x509_certificate((PKI / location).read_bytes())
        result[kind] = int(cert.not_valid_after_utc.timestamp())
    return result
