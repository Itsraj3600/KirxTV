"""Admin Telegram Bot alert helper (order approvals, movie requests, DB size cap alerts)."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

import aiohttp

logger = logging.getLogger("kirxtv.admin_bot")


class AdminTelegramBot:
    def __init__(self, bot_token: str = "", chat_id: str = "") -> None:
        self.bot_token = bot_token.strip()
        self.chat_id = chat_id.strip()

    @property
    def enabled(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    async def send_message(
        self, text: str, reply_markup: Optional[Dict[str, Any]] = None
    ) -> bool:
        if not self.enabled:
            return False
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        payload: Dict[str, Any] = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
                async with session.post(url, json=payload) as resp:
                    return resp.status == 200
        except Exception as exc:
            logger.warning("AdminTelegramBot send failed: %s", exc)
            return False

    async def notify_manual_order(self, order_code: str, amount_display: str, currency: str, ref: str) -> bool:
        text = (
            f"<b>Pending Order Verification</b>\n"
            f"Order: <code>{order_code}</code>\n"
            f"Amount: <b>{amount_display} {currency}</b>\n"
            f"Ref/UTR: <code>{ref}</code>"
        )
        markup = {
            "inline_keyboard": [
                [
                    {"text": "Approve", "callback_data": f"approve:{order_code}"},
                    {"text": "Reject", "callback_data": f"reject:{order_code}"},
                ]
            ]
        }
        return await self.send_message(text, reply_markup=markup)

    async def notify_db_size_warning(self, usage_percent: float) -> bool:
        if usage_percent < 80.0:
            return False
        level = "CRITICAL (90%+)" if usage_percent >= 90.0 else "WARNING (80%+)"
        return await self.send_message(
            f"<b>KirxTV SQLite Cap {level}</b>\nDatabase usage is at <b>{usage_percent:.1f}%</b> of 1 GB cap."
        )
