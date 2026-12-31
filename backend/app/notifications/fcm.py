"""Firebase Cloud Messaging (FCM) push helper with safe no-op fallback."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, Optional

logger = logging.getLogger("kirxtv.fcm")


class FCMNotifier:
    def __init__(self, credentials_path: str = "") -> None:
        self._enabled = False
        if credentials_path and Path(credentials_path).is_file():
            try:
                import firebase_admin
                from firebase_admin import credentials

                if not firebase_admin._apps:
                    cred = credentials.Certificate(credentials_path)
                    firebase_admin.initialize_app(cred)
                self._enabled = True
                logger.info("FCMNotifier initialized.")
            except Exception as exc:
                logger.warning("FCMNotifier disabled (%s)", exc)

    async def send_to_token(
        self, token: Optional[str], title: str, body: str, data: Optional[Dict[str, str]] = None
    ) -> bool:
        if not token or not self._enabled:
            return False
        try:
            from firebase_admin import messaging

            msg = messaging.Message(
                notification=messaging.Notification(title=title, body=body),
                data=data or {},
                token=token,
            )
            messaging.send(msg)
            return True
        except Exception as exc:
            logger.warning("FCM send failed: %s", exc)
            return False
