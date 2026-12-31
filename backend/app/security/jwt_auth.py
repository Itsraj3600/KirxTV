"""JWT access token issuance and verification."""

from __future__ import annotations

import time
from typing import Any, Dict

import jwt


def create_access_token(
    *,
    secret: str,
    user_id: int,
    role: str,
    device_id: str,
    device_class: str,
    ttl_minutes: int = 30,
) -> str:
    now = int(time.time())
    payload = {
        "sub": str(user_id),
        "role": role,
        "did": device_id,
        "dcls": device_class,
        "iat": now,
        "exp": now + (ttl_minutes * 60),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_access_token(secret: str, token: str) -> Dict[str, Any]:
    return jwt.decode(token, secret, algorithms=["HS256"])
