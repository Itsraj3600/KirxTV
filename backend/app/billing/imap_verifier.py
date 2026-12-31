"""IMAP auto-verification parser & background watcher for Interac (CA) and UPI (IN)."""

from __future__ import annotations

import asyncio
import email
import html
import imaplib
import logging
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable, Optional, Sequence

from app.billing.service import BillingService
from app.config import Settings
from app.db.database import Database

logger = logging.getLogger("kirxtv.imap")

INTERAC_AMOUNT_RE = re.compile(r"\$\s*([0-9]+(?:\.[0-9]{2}))")
UPI_AMOUNT_RE = re.compile(r"(?:Rs\.?|INR|₹)\s*([0-9]+(?:\.[0-9]{2}))", re.I)
ORDER_CODE_RE = re.compile(r"\b(KX-[A-Z0-9]{4,8})\b", re.I)
UTR_RE = re.compile(r"\b(\d{12})\b")
HTML_TAG_RE = re.compile(r"<[^>]+>")

DEFAULT_UPI_ALERT_SENDERS = (
    "alerts@sbi.co.in",
    "alerts@hdfcbank.net",
    "alerts@icicibank.com",
)


@dataclass(frozen=True)
class ParsedPaymentEmail:
    method: str  # 'interac' | 'upi'
    currency: str  # 'CAD' | 'INR'
    amount_minor: int
    order_code: Optional[str] = None
    utr: Optional[str] = None


def _extract_body_text(msg: email.message.Message) -> str:
    """Extract text/plain body, falling back to tag-stripped text/html when plain is absent."""
    plain_parts = []
    html_parts = []

    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            decoded = payload.decode("utf-8", errors="ignore")
            if ctype == "text/plain":
                plain_parts.append(decoded)
            elif ctype == "text/html":
                html_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            decoded = payload.decode("utf-8", errors="ignore")
            if msg.get_content_type() == "text/html":
                html_parts.append(decoded)
            else:
                plain_parts.append(decoded)

    if plain_parts:
        return "\n".join(plain_parts)
    if html_parts:
        stripped = HTML_TAG_RE.sub(" ", "\n".join(html_parts))
        return html.unescape(re.sub(r"\s+", " ", stripped))
    return ""


def _has_spf_and_dkim_pass(auth_results: str) -> bool:
    lower = auth_results.lower()
    return "spf=pass" in lower and "dkim=pass" in lower


def parse_payment_email(
    raw_email: bytes,
    upi_alert_senders: Sequence[str] = DEFAULT_UPI_ALERT_SENDERS,
) -> Optional[ParsedPaymentEmail]:
    """Parse an Interac e-Transfer or allowlisted Indian bank UPI credit alert email."""
    msg = email.message_from_bytes(raw_email)
    from_hdr = (msg.get("From") or "").lower()
    auth_results = msg.get("Authentication-Results") or ""

    body = _extract_body_text(msg)
    subject = msg.get("Subject") or ""
    full_text = f"{subject}\n{body}"

    # 1. Canada Interac e-Transfer (strict SPF + DKIM pass required)
    if "notify@payments.interac.ca" in from_hdr:
        if not _has_spf_and_dkim_pass(auth_results):
            logger.warning("Rejected Interac email failing SPF/DKIM: %s", auth_results)
            return None
        m_amt = INTERAC_AMOUNT_RE.search(full_text)
        if not m_amt:
            return None
        amount_minor = int(Decimal(m_amt.group(1)) * 100)
        m_code = ORDER_CODE_RE.search(full_text)
        return ParsedPaymentEmail(
            method="interac",
            currency="CAD",
            amount_minor=amount_minor,
            order_code=m_code.group(1).upper() if m_code else None,
        )

    # 2. India Bank UPI credit alert (strict sender allowlist + SPF/DKIM pass required)
    allowed_senders = [s.strip().lower() for s in upi_alert_senders if s.strip()]
    if any(sender in from_hdr for sender in allowed_senders):
        if not _has_spf_and_dkim_pass(auth_results):
            logger.warning("Rejected UPI alert email failing SPF/DKIM: %s", auth_results)
            return None
        if "upi" in full_text.lower() and any(
            kw in full_text.lower() for kw in ("credited", "received", "deposited")
        ):
            m_amt = UPI_AMOUNT_RE.search(full_text)
            if not m_amt:
                return None
            amount_minor = int(Decimal(m_amt.group(1)) * 100)
            m_code = ORDER_CODE_RE.search(full_text)
            m_utr = UTR_RE.search(full_text)
            return ParsedPaymentEmail(
                method="upi",
                currency="INR",
                amount_minor=amount_minor,
                order_code=m_code.group(1).upper() if m_code else None,
                utr=m_utr.group(1) if m_utr else None,
            )

    return None


async def match_and_verify_payment(
    db: Database, billing: BillingService, parsed: ParsedPaymentEmail
) -> Optional[dict]:
    """Match a parsed payment email against pending non-expired orders and activate subscription."""
    row = None
    if parsed.order_code:
        cur = await db.conn.execute(
            """
            SELECT order_code FROM orders
            WHERE order_code = ? AND status = 'pending'
              AND currency = ? AND unique_amount_minor = ?
              AND expires_at > datetime('now');
            """,
            (parsed.order_code, parsed.currency, parsed.amount_minor),
        )
        row = await cur.fetchone()

    if row is None and parsed.utr:
        # Strict exact-amount match required alongside UTR to prevent amount tampering
        cur = await db.conn.execute(
            """
            SELECT order_code FROM orders
            WHERE utr_or_ref = ? AND status = 'pending'
              AND currency = ? AND unique_amount_minor = ?
              AND expires_at > datetime('now');
            """,
            (parsed.utr, parsed.currency, parsed.amount_minor),
        )
        row = await cur.fetchone()

    if row is None:
        cur = await db.conn.execute(
            """
            SELECT order_code FROM orders
            WHERE status = 'pending' AND currency = ? AND unique_amount_minor = ?
              AND expires_at > datetime('now')
            ORDER BY created_at DESC
            LIMIT 1;
            """,
            (parsed.currency, parsed.amount_minor),
        )
        row = await cur.fetchone()

    if row is None:
        return None

    return await billing.approve_order(row["order_code"], source=parsed.method)


class IMAPWatcher:
    """Background task polling Gmail IMAP every 45s for Interac & UPI alerts."""

    def __init__(self, db: Database, billing: BillingService, settings: Settings) -> None:
        self.db = db
        self.billing = billing
        self.settings = settings
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if not self.settings.imap_user or not self.settings.imap_app_password:
            logger.info("IMAPWatcher disabled: IMAP_USER / IMAP_APP_PASSWORD not set.")
            return
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def _fetch_unseen_sync(self) -> list[bytes]:
        messages: list[bytes] = []
        with imaplib.IMAP4_SSL(self.settings.imap_host) as imap:
            imap.login(self.settings.imap_user, self.settings.imap_app_password)
            imap.select("INBOX")
            status_code, data = imap.search(None, "UNSEEN")
            if status_code != "OK" or not data or not data[0]:
                return messages
            for msg_id in data[0].split():
                st, msg_data = imap.fetch(msg_id, "(RFC822)")
                if st == "OK" and msg_data and isinstance(msg_data[0], tuple):
                    messages.append(msg_data[0][1])
        return messages

    async def _loop(self) -> None:
        senders: Iterable[str] = self.settings.upi_alert_sender_list
        while not self._stop_event.is_set():
            try:
                raw_emails = await asyncio.to_thread(self._fetch_unseen_sync)
                for raw in raw_emails:
                    parsed = parse_payment_email(raw, upi_alert_senders=list(senders))
                    if parsed:
                        res = await match_and_verify_payment(self.db, self.billing, parsed)
                        if res:
                            logger.info("Auto-verified order %s via IMAP (%s)", res["order_code"], parsed.method)
            except Exception as exc:
                logger.warning("IMAP poll error: %s", exc)
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(), timeout=self.settings.imap_poll_interval_seconds
                )
            except asyncio.TimeoutError:
                continue
