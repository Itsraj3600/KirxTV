"""Admin Telegram Bot alert helper + getUpdates callback poller for Approve/Reject."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

import aiohttp

from app.billing.service import BillingService

logger = logging.getLogger("kirxtv.admin_bot")


class AdminTelegramBot:
    def __init__(
        self,
        bot_token: str = "",
        chat_id: str = "",
        billing: Optional[BillingService] = None,
    ) -> None:
        self.bot_token = bot_token.strip()
        self.chat_id = str(chat_id).strip()
        self.billing = billing
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._update_offset = 0

    @property
    def enabled(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def _api_url(self, method: str) -> str:
        return f"https://api.telegram.org/bot{self.bot_token}/{method}"

    async def _post(self, method: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not self.enabled:
            return None
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
                async with session.post(self._api_url(method), json=payload) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    return None
        except Exception as exc:
            logger.warning("AdminTelegramBot %s failed: %s", method, exc)
            return None

    async def send_message(
        self, text: str, reply_markup: Optional[Dict[str, Any]] = None
    ) -> bool:
        payload: Dict[str, Any] = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        res = await self._post("sendMessage", payload)
        return res is not None

    async def notify_manual_order(
        self, order_code: str, amount_display: str, currency: str, ref: str
    ) -> bool:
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

    async def handle_callback_query(self, callback_query: Dict[str, Any]) -> Dict[str, Any]:
        """Verify admin sender strictly, execute approve/reject, and edit the Telegram message."""
        sender_id = str((callback_query.get("from") or {}).get("id", ""))
        if not self.chat_id or sender_id != self.chat_id:
            logger.warning("Ignored unauthorized Telegram callback from user %s", sender_id)
            return {"status": "unauthorized"}

        data = str(callback_query.get("data") or "")
        cb_id = callback_query.get("id")
        msg = callback_query.get("message") or {}
        msg_id = msg.get("message_id")
        chat_id = (msg.get("chat") or {}).get("id") or self.chat_id

        if ":" not in data or self.billing is None:
            return {"status": "ignored"}

        action, order_code = data.split(":", 1)
        result_text = ""
        outcome: Dict[str, Any] = {"status": "ignored"}

        try:
            if action == "approve":
                outcome = await self.billing.approve_order(order_code, source="admin")
                result_text = f"Order <code>{order_code}</code> APPROVED by admin."
            elif action == "reject":
                outcome = await self.billing.reject_order(order_code)
                result_text = f"Order <code>{order_code}</code> REJECTED by admin."
            else:
                return {"status": "ignored"}
        except Exception as exc:
            outcome = {"status": "error", "detail": str(exc)}
            result_text = f"Order <code>{order_code}</code> action failed: {exc}"

        if cb_id:
            await self._post("answerCallbackQuery", {"callback_query_id": cb_id, "text": result_text})
        if msg_id:
            await self._post(
                "editMessageText",
                {
                    "chat_id": chat_id,
                    "message_id": msg_id,
                    "text": result_text,
                    "parse_mode": "HTML",
                },
            )
        return outcome

    def start_polling(self) -> None:
        if not self.enabled or self.billing is None:
            return
        self._task = asyncio.create_task(self._poll_loop())

    async def stop_polling(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                res = await self._post(
                    "getUpdates",
                    {
                        "offset": self._update_offset,
                        "timeout": 10,
                        "allowed_updates": ["callback_query"],
                    },
                )
                for upd in (res or {}).get("result") or []:
                    self._update_offset = max(self._update_offset, int(upd["update_id"]) + 1)
                    if "callback_query" in upd:
                        await self.handle_callback_query(upd["callback_query"])
            except Exception as exc:
                logger.warning("AdminTelegramBot poll error: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=2)
            except asyncio.TimeoutError:
                continue
