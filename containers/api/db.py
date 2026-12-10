import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

DB = Path(os.getenv("DB_PATH", "/app/data/netstorage.sqlite"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    uid INTEGER NOT NULL UNIQUE,
    sid TEXT UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    is_active INTEGER NOT NULL DEFAULT 1,
    provisioned INTEGER NOT NULL DEFAULT 0,
    deleted_at INTEGER,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS admin_certificate (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    fingerprint_sha256 TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS grants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    path TEXT NOT NULL,
    scope TEXT NOT NULL CHECK (scope IN ('folder', 'file')),
    access TEXT NOT NULL CHECK (access IN ('ro', 'rw')),
    parent_traverse INTEGER NOT NULL,
    propagated_count INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE (user_id, path)
);
CREATE TABLE IF NOT EXISTS uid_counter (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    next_value INTEGER NOT NULL
);
INSERT OR IGNORE INTO uid_counter VALUES (1, 10000);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    status TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    payload_json TEXT NOT NULL,
    actor TEXT NOT NULL,
    ip TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    finished_at INTEGER
);
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    details_json TEXT NOT NULL,
    ip TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def now():
    return int(time.time())


@contextmanager
def connection():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize():
    with connection() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN IMMEDIATE")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
        for column in ("password_hash", "totp_secret_enc", "totp_enabled", "totp_last_step",
                       "failed_logins", "locked_until", "version"):
            if column in columns:
                db.execute(f"ALTER TABLE users DROP COLUMN {column}")
        db.execute("DROP TABLE IF EXISTS recovery_codes")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='certificates'").fetchone():
            db.execute("""INSERT OR IGNORE INTO admin_certificate(user_id, fingerprint_sha256)
                          SELECT u.id, c.fingerprint_sha256 FROM certificates c JOIN users u ON u.id=c.user_id
                          WHERE u.role='admin' AND u.is_active=1 AND u.provisioned=1 AND u.deleted_at IS NULL
                          AND c.status='active' AND c.expires_at>?""", (now(),))


def audit(db, actor, action, target="", details=None, ip=""):
    db.execute("""INSERT INTO audit_logs(actor, action, target, details_json, ip, created_at)
                  VALUES (?, ?, ?, ?, ?, ?)""",
               (actor, action, str(target), json.dumps(details or {}, ensure_ascii=False), ip, now()))


def reserve(db, username, role="user"):
    db.execute("BEGIN IMMEDIATE")
    existing = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if existing:
        return existing
    uid = db.execute("UPDATE uid_counter SET next_value=next_value+1 WHERE id=1 RETURNING next_value-1").fetchone()[0]
    identifier = db.execute("""INSERT INTO users(username, uid, role, created_at, updated_at)
                               VALUES (?, ?, ?, ?, ?)""", (username, uid, role, now(), now())).lastrowid
    return db.execute("SELECT * FROM users WHERE id=?", (identifier,)).fetchone()


def cache_grants(db, result):
    uid_by_sid = {row["sid"]: row["id"] for row in db.execute(
        "SELECT id, sid FROM users WHERE provisioned=1 AND deleted_at IS NULL")}
    existing = {(row["user_id"], row["path"]): row["id"] for row in db.execute("SELECT * FROM grants")}
    for grant in result["grants"]:
        user_id = uid_by_sid.get(grant["sid"])
        if user_id is None:
            continue
        db.execute("""INSERT INTO grants(user_id, path, scope, access, parent_traverse, propagated_count, created_at)
                      VALUES (?, ?, ?, ?, ?, ?, ?)
                      ON CONFLICT(user_id, path) DO UPDATE SET scope=excluded.scope, access=excluded.access,
                          parent_traverse=excluded.parent_traverse, propagated_count=excluded.propagated_count""",
                   (user_id, grant["path"], grant["scope"], grant["access"], "/" in grant["path"],
                    grant["propagated_count"], now()))
        existing.pop((user_id, grant["path"]), None)
    db.executemany("DELETE FROM grants WHERE id=?", [(key,) for key in existing.values()])
    db.execute("INSERT OR REPLACE INTO state(key, value) VALUES ('grant_drift', ?)",
               (json.dumps(result["drift"]),))
