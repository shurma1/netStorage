import hmac
import os
import re

from fastapi import APIRouter, Depends, HTTPException, Request

from db import connection, now

router = APIRouter(prefix="/api/v1/auth")


def address(request):
    return request.headers.get("X-Real-IP", "")


def certificate_user(request: Request):
    provided = request.headers.get("X-NetStorage-Proxy", "").encode()
    if not hmac.compare_digest(provided, os.environ["WEB_RPC_SECRET"].encode()):
        raise HTTPException(403, "Restricted endpoint")
    serial = request.headers.get("X-Ssl-Serial", "")
    if not re.fullmatch(r"[a-fA-F0-9]{1,40}", serial):
        raise HTTPException(403, "Active administrator certificate required")
    with connection() as db:
        user = db.execute("""SELECT u.id, u.username, c.serial FROM users u JOIN certificates c ON c.user_id=u.id
            WHERE c.serial=? AND c.status='active' AND c.expires_at>? AND u.is_active=1
            AND u.role='admin' AND u.provisioned=1 AND u.deleted_at IS NULL""",
                          (serial.upper().lstrip("0") or "0", now())).fetchone()
    if not user:
        raise HTTPException(403, "Active administrator certificate required")
    return user


def csrf_token(user):
    return hmac.digest(os.environ["WEB_RPC_SECRET"].encode(), b"csrf\0" + user["serial"].encode(), "sha256").hex()


def administrator(request: Request, user=Depends(certificate_user)):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        supplied = request.headers.get("X-CSRF-Token", "").encode()
        if not hmac.compare_digest(csrf_token(user).encode(), supplied):
            raise HTTPException(403, "Invalid CSRF token")
    return user


@router.get("/me")
def me(user=Depends(certificate_user)):
    return {"id": user["id"], "username": user["username"], "csrf": csrf_token(user)}
