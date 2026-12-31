"""HMAC-SHA256 device-bound stream tokens and in-memory concurrent stream enforcement."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Dict


class StreamTokenError(ValueError):
    """Raised when a signed stream token is invalid or expired."""


@dataclass(frozen=True)
class StreamTokenPayload:
    user_id: int
    device_id: str
    media_file_id: int
    max_res: int
    exp: int


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + pad).encode("ascii"))


def sign_stream_token(
    *,
    secret: str,
    user_id: int,
    device_id: str,
    media_file_id: int,
    max_res: int,
    ttl_seconds: int = 600,
) -> str:
    payload = {
        "u": user_id,
        "d": device_id,
        "f": media_file_id,
        "r": max_res,
        "e": int(time.time()) + ttl_seconds,
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = _b64url_encode(raw)
    sig = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64url_encode(sig)}"


def verify_stream_token(secret: str, token: str) -> StreamTokenPayload:
    if "." not in token:
        raise StreamTokenError("Malformed stream token")
    body, sig_b64 = token.split(".", 1)
    expected_sig = hmac.new(
        secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise StreamTokenError("Invalid signature encoding") from exc

    if not hmac.compare_digest(expected_sig, provided_sig):
        raise StreamTokenError("Invalid stream token signature")

    try:
        data = json.loads(_b64url_decode(body).decode("utf-8"))
        exp = int(data["e"])
        if time.time() >= exp:
            raise StreamTokenError("Stream token expired")
        return StreamTokenPayload(
            user_id=int(data["u"]),
            device_id=str(data["d"]),
            media_file_id=int(data["f"]),
            max_res=int(data["r"]),
            exp=exp,
        )
    except StreamTokenError:
        raise
    except Exception as exc:
        raise StreamTokenError("Corrupt stream token payload") from exc


class ActiveStreamRegistry:
    """In-memory active stream tracker keyed by user_id -> {device_id: last_byte_ts}."""

    def __init__(self, active_window_seconds: int = 90) -> None:
        self.active_window_seconds = active_window_seconds
        self._active: Dict[int, Dict[str, float]] = {}

    def _prune(self, user_id: int, now: float) -> Dict[str, float]:
        devices = self._active.get(user_id, {})
        cutoff = now - self.active_window_seconds
        alive = {did: ts for did, ts in devices.items() if ts >= cutoff}
        if alive:
            self._active[user_id] = alive
        else:
            self._active.pop(user_id, None)
        return alive

    def check_and_touch(self, user_id: int, device_id: str, max_screens: int) -> bool:
        """Return True if allowed (and update timestamp), False if max_screens exceeded."""
        now = time.time()
        alive = self._prune(user_id, now)
        if device_id in alive:
            alive[device_id] = now
            return True
        if len(alive) >= max_screens:
            return False
        alive[device_id] = now
        self._active[user_id] = alive
        return True

    def total_active_streams(self) -> int:
        now = time.time()
        total = 0
        for uid in list(self._active.keys()):
            total += len(self._prune(uid, now))
        return total
