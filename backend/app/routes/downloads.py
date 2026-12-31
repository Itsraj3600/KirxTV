"""Offline encrypted download license issuance & authoritative server time sync."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.db.database import Database
from app.deps import AuthContext, get_db, get_user_active_plan, require_auth
from app.security.offline_licenses import OfflineLicenseSigner

router = APIRouter(prefix="/api/downloads", tags=["downloads"])

MAX_OFFLINE_DAYS = 7
MAX_OFFLINE_HOURS = 48


class OfflineLicenseRequest(BaseModel):
    media_file_id: int = Field(gt=0)


def _parse_sqlite_utc(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


@router.post("/license")
async def issue_offline_license(
    body: OfflineLicenseRequest,
    request: Request,
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
):
    """Issue an Ed25519-signed offline license bounded by min(plan_expires_at, now + 7d)."""
    plan = await get_user_active_plan(db, auth.user_id)
    if not plan.allow_downloads:
        raise HTTPException(status_code=403, detail="DOWNLOADS_NOT_ALLOWED_ON_PLAN")

    cur_sub = await db.conn.execute(
        """
        SELECT expires_at FROM subscriptions
        WHERE user_id = ? AND status IN ('active', 'trial') AND expires_at > datetime('now')
        ORDER BY expires_at DESC LIMIT 1;
        """,
        (auth.user_id,),
    )
    sub_row = await cur_sub.fetchone()
    if sub_row is None:
        raise HTTPException(status_code=403, detail="SUBSCRIPTION_REQUIRED")

    cur_mf = await db.conn.execute(
        "SELECT id, file_size, mime_type FROM media_files WHERE id = ?;",
        (body.media_file_id,),
    )
    mf = await cur_mf.fetchone()
    if mf is None:
        raise HTTPException(status_code=404, detail="Media file not found")

    now_dt = datetime.now(timezone.utc)
    plan_exp_dt = _parse_sqlite_utc(sub_row["expires_at"])
    capped_exp_dt = min(plan_exp_dt, now_dt + timedelta(days=MAX_OFFLINE_DAYS))

    signer: OfflineLicenseSigner = request.app.state.offline_signer
    content_key_b64 = signer.generate_aes256_content_key_b64()

    payload = {
        "media_file_id": int(mf["id"]),
        "user_id": auth.user_id,
        "device_id": auth.device_id,
        "expires_at": int(capped_exp_dt.timestamp()),
        "max_offline_hours": MAX_OFFLINE_HOURS,
        "issued_server_time": int(now_dt.timestamp()),
    }
    payload_b64, sig_b64 = signer.sign_license(payload)

    await db.conn.execute(
        """
        INSERT INTO offline_licenses (user_id, device_id, media_file_id, content_key_wrapped, expires_at, max_offline_hours)
        VALUES (?, ?, ?, ?, ?, ?);
        """,
        (
            auth.user_id,
            auth.device_id,
            int(mf["id"]),
            content_key_b64,
            capped_exp_dt.strftime("%Y-%m-%d %H:%M:%S"),
            MAX_OFFLINE_HOURS,
        ),
    )
    await db.conn.commit()

    return {
        "license_payload_b64": payload_b64,
        "signature_b64": sig_b64,
        "public_key_b64": signer.public_key_b64,
        "content_key_b64": content_key_b64,
        "payload": payload,
    }


@router.post("/sync-time")
async def sync_server_time(_auth: AuthContext = Depends(require_auth)):
    """Authoritative server UTC epoch seconds for monotonic anti-clock-rollback check."""
    return {"server_time": int(time.time())}
