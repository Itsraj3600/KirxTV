"""Shared FastAPI dependencies: current user, active plan, admin guard."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings
from app.db.database import Database
from app.media.base import MediaRegistry
from app.media.indexer import MediaIndexer
from app.security.jwt_auth import decode_access_token
from app.security.stream_tokens import ActiveStreamRegistry

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    user_id: int
    role: str
    device_id: str
    device_class: str


@dataclass(frozen=True)
class ActivePlan:
    code: str
    name: str
    max_screens: int
    max_resolution: int
    allow_tv: bool
    allow_pc: bool
    allow_external_display: bool
    allow_downloads: bool


FREE_PLAN = ActivePlan(
    code="free",
    name="Free",
    max_screens=0,
    max_resolution=0,
    allow_tv=False,
    allow_pc=False,
    allow_external_display=False,
    allow_downloads=False,
)


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Database:
    return request.app.state.db


def get_media_registry(request: Request) -> MediaRegistry:
    return request.app.state.media_registry


def get_indexer(request: Request) -> MediaIndexer:
    return request.app.state.indexer


def get_stream_registry(request: Request) -> ActiveStreamRegistry:
    return request.app.state.stream_registry


async def get_optional_auth(
    request: Request,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Optional[AuthContext]:
    if creds is None:
        return None
    settings: Settings = request.app.state.settings
    try:
        payload = decode_access_token(settings.jwt_secret, creds.credentials)
        return AuthContext(
            user_id=int(payload["sub"]),
            role=str(payload.get("role", "user")),
            device_id=str(payload["did"]),
            device_class=str(payload.get("dcls", "mobile")),
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
        )


async def require_auth(
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Database = Depends(get_db),
) -> AuthContext:
    if auth is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    cur = await db.conn.execute(
        "SELECT is_banned FROM users WHERE id = ?;", (auth.user_id,)
    )
    row = await cur.fetchone()
    if row is None or row["is_banned"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled or not found",
        )
    return auth


async def require_admin(auth: AuthContext = Depends(require_auth)) -> AuthContext:
    if auth.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return auth


async def get_user_active_plan(db: Database, user_id: int) -> ActivePlan:
    """Resolve user's highest active/trial subscription plan, or FREE_PLAN."""
    cur = await db.conn.execute(
        """
        SELECT p.code, p.name, p.max_screens, p.max_resolution,
               p.allow_tv, p.allow_pc, p.allow_external_display, p.allow_downloads
        FROM subscriptions s
        JOIN plans p ON p.id = s.plan_id
        WHERE s.user_id = ?
          AND s.status IN ('active', 'trial')
          AND s.expires_at > datetime('now')
        ORDER BY p.max_resolution DESC, s.expires_at DESC
        LIMIT 1;
        """,
        (user_id,),
    )
    row = await cur.fetchone()
    if row is None:
        return FREE_PLAN
    return ActivePlan(
        code=row["code"],
        name=row["name"],
        max_screens=int(row["max_screens"]),
        max_resolution=int(row["max_resolution"]),
        allow_tv=bool(row["allow_tv"]),
        allow_pc=bool(row["allow_pc"]),
        allow_external_display=bool(row["allow_external_display"]),
        allow_downloads=bool(row["allow_downloads"]),
    )
