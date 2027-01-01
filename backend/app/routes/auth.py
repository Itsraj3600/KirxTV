"""Authentication & device session management endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.config import Settings
from app.db.database import Database
from app.deps import AuthContext, get_db, get_settings_dep, get_user_active_plan, require_auth
from app.security.jwt_auth import create_access_token
from app.security.passwords import (
    generate_refresh_token,
    hash_password,
    hash_token,
    normalize_email,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=80)
    device_id: str = Field(min_length=4, max_length=128)
    device_name: str = Field(default="Android Device", max_length=80)
    device_class: Literal["mobile", "tv", "pc"] = "mobile"


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    device_id: str = Field(min_length=4, max_length=128)
    device_name: str = Field(default="Android Device", max_length=80)
    device_class: Literal["mobile", "tv", "pc"] = "mobile"


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=16)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=16)


async def _issue_session_tokens(
    db: Database,
    settings: Settings,
    user_id: int,
    role: str,
    device_id: str,
    device_name: str,
    device_class: str,
    client_ip: str,
) -> dict:
    raw_refresh = generate_refresh_token()
    refresh_hash = hash_token(raw_refresh)

    await db.conn.execute(
        """
        INSERT INTO sessions (user_id, device_id, device_name, device_class, refresh_token_hash, last_ip)
        VALUES (?, ?, ?, ?, ?, ?);
        """,
        (user_id, device_id, device_name, device_class, refresh_hash, client_ip),
    )
    await db.conn.commit()

    access_token = create_access_token(
        secret=settings.jwt_secret,
        user_id=user_id,
        role=role,
        device_id=device_id,
        device_class=device_class,
        ttl_minutes=settings.jwt_access_ttl_minutes,
    )
    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in": settings.jwt_access_ttl_minutes * 60,
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    request: Request,
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
):
    norm_email = normalize_email(body.email)
    cur = await db.conn.execute("SELECT id FROM users WHERE email = ?;", (norm_email,))
    if await cur.fetchone() is not None:
        raise HTTPException(status_code=409, detail="Email already registered")

    # First registered user or configured OWNER_EMAILS gets admin + full Pro Family access
    cur_count = await db.conn.execute("SELECT COUNT(*) FROM users;")
    user_count = (await cur_count.fetchone())[0]
    is_owner = user_count == 0 or norm_email in settings.owner_email_set
    role = "admin" if is_owner else "user"

    pw_hash = hash_password(body.password)
    cur_ins = await db.conn.execute(
        """
        INSERT INTO users (email, password_hash, display_name, role)
        VALUES (?, ?, ?, ?);
        """,
        (norm_email, pw_hash, body.display_name or norm_email.split("@")[0], role),
    )
    user_id = int(cur_ins.lastrowid)

    if is_owner:
        cur_pro = await db.conn.execute("SELECT id FROM plans WHERE code = 'pro_family';")
        pro_row = await cur_pro.fetchone()
        if pro_row is not None:
            await db.conn.execute(
                """
                INSERT INTO subscriptions (user_id, plan_id, status, starts_at, expires_at, source)
                VALUES (?, ?, 'active', datetime('now'), datetime('now', '+3650 days'), 'admin');
                """,
                (user_id, int(pro_row["id"])),
            )

    await db.conn.commit()

    client_ip = request.client.host if request.client else ""
    tokens = await _issue_session_tokens(
        db, settings, user_id, role, body.device_id, body.device_name, body.device_class, client_ip
    )
    return {"user": {"id": user_id, "email": norm_email, "role": role}, **tokens}


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
):
    norm_email = normalize_email(body.email)
    cur = await db.conn.execute(
        "SELECT id, email, password_hash, role, is_banned FROM users WHERE email = ?;",
        (norm_email,),
    )
    user = await cur.fetchone()
    if user is None or not user["password_hash"] or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if user["is_banned"]:
        raise HTTPException(status_code=403, detail="Account is banned")

    # Enforce Phone-Only plan restriction on TV/PC logins when user has an active mobile-only plan
    plan = await get_user_active_plan(db, int(user["id"]))
    if plan.code != "free":
        if body.device_class == "tv" and not plan.allow_tv:
            raise HTTPException(status_code=403, detail="PLAN_DEVICE_NOT_ALLOWED")
        if body.device_class == "pc" and not plan.allow_pc:
            raise HTTPException(status_code=403, detail="PLAN_DEVICE_NOT_ALLOWED")

    client_ip = request.client.host if request.client else ""
    tokens = await _issue_session_tokens(
        db,
        settings,
        int(user["id"]),
        user["role"],
        body.device_id,
        body.device_name,
        body.device_class,
        client_ip,
    )
    return {
        "user": {"id": int(user["id"]), "email": user["email"], "role": user["role"], "plan": plan.code},
        **tokens,
    }


@router.post("/refresh")
async def refresh(
    body: RefreshRequest,
    request: Request,
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
):
    token_h = hash_token(body.refresh_token)
    cur = await db.conn.execute(
        """
        SELECT s.id, s.user_id, s.device_id, s.device_name, s.device_class, s.revoked_at,
               u.role, u.is_banned
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.refresh_token_hash = ?;
        """,
        (token_h,),
    )
    row = await cur.fetchone()
    if row is None or row["revoked_at"] is not None or row["is_banned"]:
        raise HTTPException(status_code=401, detail="Invalid or revoked refresh token")

    # Rotate refresh token
    await db.conn.execute(
        "UPDATE sessions SET revoked_at = datetime('now') WHERE id = ?;", (row["id"],)
    )
    client_ip = request.client.host if request.client else ""
    return await _issue_session_tokens(
        db,
        settings,
        int(row["user_id"]),
        row["role"],
        row["device_id"],
        row["device_name"],
        row["device_class"],
        client_ip,
    )


@router.post("/logout")
async def logout(body: LogoutRequest, db: Database = Depends(get_db)):
    token_h = hash_token(body.refresh_token)
    await db.conn.execute(
        "UPDATE sessions SET revoked_at = datetime('now') WHERE refresh_token_hash = ?;",
        (token_h,),
    )
    await db.conn.commit()
    return {"status": "logged_out"}


@router.get("/devices")
async def list_devices(
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
):
    cur = await db.conn.execute(
        """
        SELECT id, device_id, device_name, device_class, last_ip, last_active_at
        FROM sessions
        WHERE user_id = ? AND revoked_at IS NULL
        ORDER BY last_active_at DESC;
        """,
        (auth.user_id,),
    )
    rows = [dict(r) for r in await cur.fetchall()]
    return {"devices": rows}


@router.delete("/devices/{session_id}")
async def revoke_device(
    session_id: int,
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
):
    cur = await db.conn.execute(
        "UPDATE sessions SET revoked_at = datetime('now') WHERE id = ? AND user_id = ?;",
        (session_id, auth.user_id),
    )
    await db.conn.commit()
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Device session not found")
    return {"status": "revoked", "session_id": session_id}


# Milestone 5: Android TV / Fire TV QR + 6-Digit Code Login
import hmac
import secrets
import time
from typing import Dict, Any

from fastapi import Query

_TV_CODES: Dict[str, Dict[str, Any]] = {}


class TvCodeRequest(BaseModel):
    device_id: str = Field(min_length=4, max_length=128)
    device_name: str = Field(default="Android TV", max_length=80)


class TvCodeApproveRequest(BaseModel):
    code: str = Field(min_length=6, max_length=6)


@router.post("/tv-code")
async def create_tv_code(body: TvCodeRequest):
    """Generate a 6-digit TV login code + QR payload + poll_secret valid for 5 minutes."""
    now = time.time()
    for k in [k for k, v in _TV_CODES.items() if v["expires_at"] <= now]:
        _TV_CODES.pop(k, None)

    code = f"{secrets.randbelow(900000) + 100000}"
    poll_secret = secrets.token_urlsafe(24)
    _TV_CODES[code] = {
        "device_id": body.device_id,
        "device_name": body.device_name,
        "poll_secret": poll_secret,
        "status": "pending",
        "expires_at": now + 300,
        "tokens": None,
    }
    return {
        "code": code,
        "poll_secret": poll_secret,
        "qr_payload": f"kirxtv://tv-login?code={code}",
        "expires_in": 300,
    }


@router.post("/tv-code/approve")
async def approve_tv_code(
    body: TvCodeApproveRequest,
    request: Request,
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
):
    """Called by logged-in Phone app; enforces plan.allow_tv == true."""
    entry = _TV_CODES.get(body.code)
    if entry is None or entry["expires_at"] <= time.time():
        raise HTTPException(status_code=404, detail="TV code invalid or expired")

    plan = await get_user_active_plan(db, auth.user_id)
    if not plan.allow_tv:
        raise HTTPException(status_code=403, detail="PLAN_DEVICE_NOT_ALLOWED")

    client_ip = request.client.host if request.client else ""
    tokens = await _issue_session_tokens(
        db=db,
        settings=settings,
        user_id=auth.user_id,
        role=auth.role,
        device_id=entry["device_id"],
        device_name=entry["device_name"],
        device_class="tv",
        client_ip=client_ip,
    )
    entry["status"] = "approved"
    entry["tokens"] = tokens
    return {"status": "approved", "code": body.code}


@router.get("/tv-code/{code}/poll")
async def poll_tv_code(code: str, poll_secret: str = Query(..., min_length=16)):
    entry = _TV_CODES.get(code)
    if entry is None or entry["expires_at"] <= time.time():
        raise HTTPException(status_code=404, detail="TV code invalid or expired")
    if not hmac.compare_digest(entry["poll_secret"], poll_secret):
        raise HTTPException(status_code=403, detail="INVALID_POLL_SECRET")
    if entry["status"] != "approved":
        return {"status": "pending"}
    tokens = entry["tokens"]
    _TV_CODES.pop(code, None)  # One-time retrieval
    return {"status": "approved", **tokens}
