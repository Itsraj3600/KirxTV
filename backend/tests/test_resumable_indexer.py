"""Tests for 50,000+ file resumable Telegram channel indexer checkpoints and auto-stop."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.db.database import Database
from app.media.indexer import MediaIndexer
from app.metadata.tmdb import TMDbClient


class FakeTelegramChannelClient:
    def __init__(self, messages_by_id: dict[int, object]) -> None:
        self.messages_by_id = messages_by_id
        self.requested_batches: list[list[int]] = []

    async def get_messages(self, chat_id: int, ids: list[int]):
        self.requested_batches.append(ids)
        return [self.messages_by_id.get(i) for i in ids]


@pytest.mark.asyncio
async def test_resumable_indexer_checkpoints_and_empty_batch_stop(tmp_path: Path):
    db = Database(str(tmp_path / "indexer_test.db"))
    await db.connect()
    try:
        indexer = MediaIndexer(db=db, tmdb=TMDbClient(api_key=""))
        msgs = {
            1: SimpleNamespace(
                id=1,
                empty=False,
                video=SimpleNamespace(
                    file_unique_id="u-1",
                    file_name="[1TamilMV] Inception.2010.1080p.HEVC.mkv",
                    file_size=1024,
                    mime_type="video/x-matroska",
                    duration=7200,
                ),
                document=None,
            ),
            2: SimpleNamespace(
                id=2,
                empty=False,
                video=SimpleNamespace(
                    file_unique_id="u-2",
                    file_name="@CINE3600 Interstellar.2014.2160p.4K.mkv",
                    file_size=2048,
                    mime_type="video/x-matroska",
                    duration=9000,
                ),
                document=None,
            ),
        }
        client = FakeTelegramChannelClient(msgs)

        # Pass 1: scans from 1, stops cleanly after max_empty_batches=2 instead of scanning to 50000
        res1 = await indexer.index_telegram_channel(
            client, chat_id=-100999, start_id=None, end_id=50000, max_empty_batches=2
        )
        assert res1["indexed"] == 2
        assert res1["last_message_id"] == 2
        assert len(client.requested_batches) <= 3

        # Add message 3 and run Pass 2 with start_id=None -> MUST resume from message 3!
        msgs[3] = SimpleNamespace(
            id=3,
            empty=False,
            video=SimpleNamespace(
                file_unique_id="u-3",
                file_name="Dune.2021.1080p.mkv",
                file_size=1500,
                mime_type="video/x-matroska",
                duration=8000,
            ),
            document=None,
        )
        client.requested_batches.clear()
        res2 = await indexer.index_telegram_channel(
            client, chat_id=-100999, start_id=None, end_id=50000, max_empty_batches=2
        )
        assert client.requested_batches[0][0] == 3  # Resumed from checkpoint + 1!
        assert res2["indexed"] == 1
        assert res2["last_message_id"] == 3

        st = await indexer.get_status()
        assert st["channels"][0]["indexed_count"] == 3
        assert st["channels"][0]["last_message_id"] == 3
    finally:
        await db.close()
