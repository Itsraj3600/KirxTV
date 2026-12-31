"""Multi-client Telegram ByteStreamer behind the MediaSource interface.

Ported cleanly from the multi-client ByteStreamer pattern (3-6 bot tokens
round-robin / least-loaded, HTTP 206 Partial Content, 512 KB - 1 MB chunk
prefetch) with zero MongoDB/umongo/OpenCV dependencies.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

from app.media.base import MediaInfo, MediaSource

logger = logging.getLogger("kirxtv.bytestreamer")


class TelegramByteStreamer(MediaSource):
    """Multi-client Telegram MTProto ByteStreamer with chunk prefetching and media TTL cache."""

    source_type = "telegram"

    def __init__(
        self,
        api_id: int,
        api_hash: str,
        bot_tokens: List[str],
        chunk_size: int = 524288,
        prefetch_chunks: int = 2,
        media_cache_ttl_seconds: int = 600,
    ) -> None:
        self.api_id = api_id
        self.api_hash = api_hash
        self.bot_tokens = bot_tokens
        self.chunk_size = chunk_size
        self.prefetch_chunks = prefetch_chunks
        self.media_cache_ttl_seconds = media_cache_ttl_seconds

        self.clients: Dict[int, Any] = {}
        self.work_loads: Dict[int, int] = {}
        # Cache (chat_id, message_id) -> (media_obj, expires_at_monotonic)
        self._media_cache: Dict[Tuple[int, int], Tuple[Any, float]] = {}
        self._started = False

    async def start(self) -> None:
        if self._started or not self.bot_tokens or not self.api_id or not self.api_hash:
            if not self.bot_tokens:
                logger.info("TelegramByteStreamer skipped: no TG_BOT_TOKENS configured.")
            return

        try:
            from pyrogram import Client  # pyrofork exposes pyrogram namespace
        except ImportError:
            logger.warning("pyrofork/pyrogram not installed; TelegramByteStreamer disabled.")
            return

        for idx, token in enumerate(self.bot_tokens):
            client = Client(
                name=f"kirxtv_bot_{idx}",
                api_id=self.api_id,
                api_hash=self.api_hash,
                bot_token=token,
                in_memory=True,
                no_updates=True,
            )
            await client.start()
            self.clients[idx] = client
            self.work_loads[idx] = 0
            logger.info("Started Telegram ByteStreamer worker client #%d", idx)

        self._started = True

    async def stop(self) -> None:
        for idx, client in list(self.clients.items()):
            try:
                await client.stop()
            except Exception as exc:
                logger.warning("Error stopping Telegram client #%d: %s", idx, exc)
        self.clients.clear()
        self.work_loads.clear()
        self._started = False

    def _pick_client(self) -> Tuple[int, Any]:
        if not self.clients:
            raise RuntimeError("No active Telegram ByteStreamer clients available.")
        idx = min(self.work_loads, key=self.work_loads.get)
        return idx, self.clients[idx]

    @staticmethod
    def _parse_source_ref(source_ref: str) -> Tuple[Optional[int], Optional[int]]:
        """Parse 'chat_id:message_id' format if present."""
        if ":" in source_ref:
            left, right = source_ref.split(":", 1)
            if left.lstrip("-").isdigit() and right.isdigit():
                return int(left), int(right)
        return None, None

    async def _get_media(self, client: Any, chat_id: int, message_id: int) -> Any:
        key = (chat_id, message_id)
        now = time.monotonic()
        cached = self._media_cache.get(key)
        if cached is not None and cached[1] > now:
            return cached[0]

        msg = await client.get_messages(chat_id, message_id)
        media = msg.video or msg.document
        if media is None:
            raise FileNotFoundError(f"No video/document in Telegram message {chat_id}:{message_id}")
        self._media_cache[key] = (media, now + self.media_cache_ttl_seconds)
        return media

    async def get_info(self, source_ref: str) -> MediaInfo:
        idx, client = self._pick_client()
        chat_id, message_id = self._parse_source_ref(source_ref)
        if chat_id is None or message_id is None:
            raise ValueError(f"Unsupported Telegram source_ref format: {source_ref}")

        media = await self._get_media(client, chat_id, message_id)

        return MediaInfo(
            source_ref=source_ref,
            file_size=int(media.file_size),
            mime_type=getattr(media, "mime_type", None) or "video/x-matroska",
            file_name=getattr(media, "file_name", None) or f"telegram_{message_id}.mkv",
        )

    async def stream_range(
        self, source_ref: str, start: int, end: int
    ) -> AsyncIterator[bytes]:
        """Stream exact byte range [start, end] using least-loaded bot + prefetch queue."""
        idx, client = self._pick_client()
        self.work_loads[idx] += 1
        chat_id, message_id = self._parse_source_ref(source_ref)
        if chat_id is None or message_id is None:
            self.work_loads[idx] = max(0, self.work_loads[idx] - 1)
            raise ValueError(f"Unsupported Telegram source_ref format: {source_ref}")

        queue: asyncio.Queue[Optional[bytes]] = asyncio.Queue(maxsize=self.prefetch_chunks)
        error_holder: List[BaseException] = []

        async def _producer() -> None:
            try:
                media = await self._get_media(client, chat_id, message_id)

                # Pyrogram stream_media offset is in 1 MB chunks (1048576 bytes)
                tg_chunk_size = 1024 * 1024
                first_chunk_index = start // tg_chunk_size
                first_chunk_skip = start % tg_chunk_size
                bytes_needed = end - start + 1
                chunk_limit = (first_chunk_skip + bytes_needed + tg_chunk_size - 1) // tg_chunk_size

                sent = 0
                is_first = True
                async for raw_chunk in client.stream_media(
                    media, offset=first_chunk_index, limit=chunk_limit
                ):
                    data = bytes(raw_chunk)
                    if is_first:
                        data = data[first_chunk_skip:]
                        is_first = False
                    remaining = bytes_needed - sent
                    if len(data) > remaining:
                        data = data[:remaining]
                    if data:
                        await queue.put(data)
                        sent += len(data)
                    if sent >= bytes_needed:
                        break
            except BaseException as exc:
                error_holder.append(exc)
            finally:
                await queue.put(None)

        producer_task = asyncio.create_task(_producer())
        try:
            while True:
                chunk = await queue.get()
                if chunk is None:
                    break
                yield chunk
            if error_holder:
                raise error_holder[0]
        finally:
            if not producer_task.done():
                producer_task.cancel()
            self.work_loads[idx] = max(0, self.work_loads[idx] - 1)
