import hmac
import io
import os
import re
import secrets
import threading
from datetime import datetime, timezone

import jwt
import pyotp
import qrcode
import qrcode.image.svg
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from db import audit, connection, now

router = APIRouter(prefix="/api/v1/auth")
COOKIE = "__Host-netstorage"
LIFETIME = 12 * 60 * 60
LOCK = threading.RLock()
HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY = HASHER.hash(secrets.token_urlsafe(24))


class Login(BaseModel):
    u: str = Field(max_length=32)
    p: str = Field(max_length=128)
    code: str | None = Field(default=None, max_length=64)


class Confirmation(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")


def proxy(request):
    provided = request.headers.get("X-NetStorage-Proxy", "").encode()
    if not hmac.compare_digest(provided, os.environ["WEB_RPC_SECRET"].encode()):
        raise HTTPException(403, "Restricted endpoint")


def address(request):
    return request.headers.get("X-Real-IP", "")


def cert_serial(request):
    serial = request.headers.get("X-Ssl-Serial", "")
    if not re.fullmatch(r"[a-fA-F0-9]{1,40}", serial):
        raise HTTPException(403, "Active administrator certificate required")
    return serial.upper().lstrip("0") or "0"


def certificate_user(request: Request):
    proxy(request)
    serial = cert_serial(request)
    with connection() as db:
        user = db.execute("""SELECT u.* FROM users u JOIN certificates c ON c.user_id=u.id
            WHERE c.serial=? AND c.status='active' AND c.expires_at>? AND u.is_active=1
            AND u.role='admin' AND u.provisioned=1 AND u.deleted_at IS NULL""", (serial, now())).fetchone()
    if not user:
        raise HTTPException(403, "Active administrator certificate required")
    return user


def key():
    return os.environ["JWT_SECRET"]


def cipher():
    return Fernet(os.environ["TOTP_ENC_KEY"].encode())


def create_session(response, request, user):
    csrf = secrets.token_urlsafe(24)
    token = jwt.encode({"sub": str(user["id"]), "cert": cert_serial(request), "iat": now(),
                        "exp": now() + LIFETIME, "version": user["version"], "csrf": csrf,
                        "enrolled": bool(user["totp_enabled"])}, key(), algorithm="HS256")
    response.set_cookie(COOKIE, token, max_age=LIFETIME, httponly=True, secure=True, samesite="strict", path="/")
    return identity(user, csrf)


def identity(user, csrf):
    return {"id": user["id"], "username": user["username"], "totp_enabled": bool(user["totp_enabled"]),
            "csrf": csrf}


def session(request: Request, user=Depends(certificate_user)):
    try:
        token = jwt.decode(request.cookies.get(COOKIE, ""), key(), algorithms=["HS256"],
                           options={"require": ["sub", "iat", "exp", "cert", "version", "csrf", "enrolled"]})
    except jwt.InvalidTokenError as error:
        raise HTTPException(401, "Sign in required") from error
    if (token["sub"] != str(user["id"]) or token["cert"] != cert_serial(request)
            or token["version"] != user["version"]):
        raise HTTPException(401, "Session expired")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        supplied = request.headers.get("X-CSRF-Token", "").encode()
        if not hmac.compare_digest(token["csrf"].encode(), supplied):
            raise HTTPException(403, "Invalid CSRF token")
    return user, token


def administrator(state=Depends(session)):
    user, token = state
    if not user["totp_enabled"] or not token["enrolled"]:
        raise HTTPException(403, "Set up two-factor authentication")
    return user


def checked_password(password_hash, supplied):
    try:
        return HASHER.verify(password_hash, supplied)
    except VerificationError:
        return False


def recovery_hash(code):
    return hmac.digest(key().encode(), b"recovery\0" + code.strip().upper().encode(), "sha256").hex()


def time_step(secret, code, last):
    if not code or not re.fullmatch(r"[0-9]{6}", code):
        return None
    otp = pyotp.TOTP(secret)
    step = otp.timecode(datetime.now(timezone.utc))
    for candidate in (step, step - 1, step + 1):
        if candidate > last and hmac.compare_digest(otp.generate_otp(candidate), code):
            return candidate
    return None


def second_factor(db, user, code):
    secret = cipher().decrypt(user["totp_secret_enc"].encode()).decode()
    step = time_step(secret, code, user["totp_last_step"])
    if step is not None:
        db.execute("UPDATE users SET totp_last_step=? WHERE id=?", (step, user["id"]))
        return True
    if code:
        return db.execute("""UPDATE recovery_codes SET used_at=? WHERE user_id=? AND hash=? AND used_at IS NULL""",
                          (now(), user["id"], recovery_hash(code))).rowcount == 1
    return False


def fail(db, user, ip):
    attempts = user["failed_logins"] + 1
    until = now() + 900 if attempts >= 5 else 0
    db.execute("UPDATE users SET failed_logins=?, locked_until=? WHERE id=?",
               (0 if until else attempts, until, user["id"]))
    audit(db, user["username"], "auth.failure", ip=ip)


@router.post("/login")
def login(body: Login, request: Request, response: Response, owner=Depends(certificate_user)):
    with LOCK, connection() as db:
        user = db.execute("SELECT * FROM users WHERE id=?", (owner["id"],)).fetchone()
        if user["locked_until"] > now():
            raise HTTPException(429, "Account locked for 15 minutes")
        matched = body.u == user["username"]
        valid = checked_password(user["password_hash"] if matched else DUMMY, body.p) and matched
        if valid and user["totp_enabled"]:
            valid = second_factor(db, user, body.code)
        if valid:
            db.execute("UPDATE users SET failed_logins=0, locked_until=0 WHERE id=?", (user["id"],))
            audit(db, user["username"], "auth.login", ip=address(request))
        else:
            fail(db, user, address(request))
    if not valid:
        raise HTTPException(401, "Invalid credentials or verification code")
    return create_session(response, request, user)


@router.get("/me")
def me(state=Depends(session)):
    return identity(state[0], state[1]["csrf"])


@router.post("/logout", status_code=204)
def logout(response: Response, request: Request, state=Depends(session)):
    user, _ = state
    with connection() as db:
        db.execute("UPDATE users SET version=version+1 WHERE id=?", (user["id"],))
        audit(db, user["username"], "auth.logout", ip=address(request))
    response.delete_cookie(COOKIE, httponly=True, secure=True, samesite="strict", path="/")


@router.post("/2fa/setup")
def setup(state=Depends(session)):
    with LOCK, connection() as db:
        user = db.execute("SELECT * FROM users WHERE id=?", (state[0]["id"],)).fetchone()
        if user["totp_enabled"]:
            raise HTTPException(409, "Two-factor authentication is enabled")
        if user["locked_until"] > now():
            raise HTTPException(429, "Account locked for 15 minutes")
        if user["totp_secret_enc"]:
            secret = cipher().decrypt(user["totp_secret_enc"].encode()).decode()
        else:
            secret = pyotp.random_base32()
            db.execute("UPDATE users SET totp_secret_enc=? WHERE id=?", (cipher().encrypt(secret.encode()).decode(),
                                                                         user["id"]))
    uri = pyotp.TOTP(secret).provisioning_uri(name=user["username"], issuer_name="NetStorage")
    qr = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage)
    markup = io.BytesIO()
    qr.save(markup)
    return {"uri": uri, "secret": secret, "qr_svg": markup.getvalue().decode()}


@router.post("/2fa/confirm")
def confirm(body: Confirmation, request: Request, response: Response, state=Depends(session)):
    with LOCK, connection() as db:
        user = db.execute("SELECT * FROM users WHERE id=?", (state[0]["id"],)).fetchone()
        if user["totp_enabled"] or not user["totp_secret_enc"]:
            raise HTTPException(409, "Start two-factor setup first")
        if user["locked_until"] > now():
            raise HTTPException(429, "Account locked for 15 minutes")
        secret = cipher().decrypt(user["totp_secret_enc"].encode()).decode()
        step = time_step(secret, body.code, -1)
        if step is None:
            fail(db, user, address(request))
        else:
            codes = [secrets.token_hex(8).upper() for _ in range(10)]
            db.execute("DELETE FROM recovery_codes WHERE user_id=?", (user["id"],))
            db.executemany("INSERT INTO recovery_codes(user_id, hash) VALUES (?, ?)",
                           [(user["id"], recovery_hash(code)) for code in codes])
            user = db.execute("""UPDATE users SET totp_enabled=1, totp_last_step=?, version=version+1,
                                 failed_logins=0, locked_until=0 WHERE id=? RETURNING *""",
                              (step, user["id"])).fetchone()
            audit(db, user["username"], "auth.2fa_enabled", ip=address(request))
    if step is None:
        raise HTTPException(422, "Invalid verification code")
    return {**create_session(response, request, user), "recovery_codes": codes}
