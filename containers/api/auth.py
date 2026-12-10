import hashlib
import hmac
import os
import ssl
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Request

from db import connection

router = APIRouter(prefix="/api/v1/auth")


def address(request):
    return request.headers.get("X-Real-IP", "")


def certificate_fingerprint(pem: str):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem.strip())).hexdigest()


def certificate_user(request: Request):
    provided = request.headers.get("X-NetStorage-Proxy", "").encode()
    if not hmac.compare_digest(provided, os.environ["WEB_RPC_SECRET"].encode()):
        raise HTTPException(403, "Restricted endpoint")
    try:
        fingerprint = certificate_fingerprint(unquote(request.headers.get("X-Admin-Certificate", "")))
    except ValueError as error:
        raise HTTPException(403, "Active administrator certificate required") from error
    with connection() as db:
        user = db.execute("""SELECT u.id, u.username, c.fingerprint_sha256 FROM users u
            JOIN admin_certificate c ON c.user_id=u.id
            WHERE c.fingerprint_sha256=? AND u.is_active=1
            AND u.role='admin' AND u.provisioned=1 AND u.deleted_at IS NULL""", (fingerprint,)).fetchone()
    if not user:
        raise HTTPException(403, "Active administrator certificate required")
    return user


def csrf_token(user):
    return hmac.digest(os.environ["WEB_RPC_SECRET"].encode(), b"csrf\0" + user["fingerprint_sha256"].encode(), "sha256").hex()


def administrator(request: Request, user=Depends(certificate_user)):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        supplied = request.headers.get("X-CSRF-Token", "").encode()
        if not hmac.compare_digest(csrf_token(user).encode(), supplied):
            raise HTTPException(403, "Invalid CSRF token")
    return user


@router.get("/me")
def me(user=Depends(certificate_user)):
    return {"id": user["id"], "username": user["username"], "csrf": csrf_token(user)}
