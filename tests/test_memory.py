"""Unit tests for Hindsight memory layer (builders, readiness states, error handling)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import aiohttp
from hindsight_client_api.exceptions import ApiException

from contentmemory.config import Settings
from contentmemory.memory import ContentMemoryStore, MemoryServiceError


def _make_settings(bank_id: str = "test-bank") -> Settings:
    return Settings(
        hindsight_api_url="https://api.hindsight.ai",
        hindsight_api_key="hsk_test_dummy",
        groq_api_key="gsk_test_dummy",
        groq_model="openai/gpt-oss-120b",
        bank_id=bank_id,
        template_path=REPO_ROOT / "agent" / "content-strategist" / "bank-template.json",
    )


class TestContentMemoryStore(unittest.TestCase):
    def test_missing_hindsight_credentials_raises(self) -> None:
        bad = Settings(
            hindsight_api_url="",
            hindsight_api_key="",
            groq_api_key="gsk_x",
            groq_model="openai/gpt-oss-120b",
            bank_id="b",
            template_path=REPO_ROOT / "agent" / "content-strategist" / "bank-template.json",
        )
        with self.assertRaises(MemoryServiceError):
            ContentMemoryStore(bad)

    def test_build_post_item_preserves_email_open_rate_and_synthetic_tag(self) -> None:
        store = ContentMemoryStore(_make_settings())
        item = store.build_post_item(
            {
                "post_id": "fd-099",
                "synthetic": True,
                "channel": "email",
                "format": "teardown",
                "topic": "support automation",
                "persona": "Priya",
                "author": "Maya Patel",
                "published_at": "2026-12-03T14:00:00Z",
                "title": "Newsletter: 28-min first reply",
                "subject_line": "28-min first reply",
                "hook": "Short subject test",
                "summary": "Practical walkthrough",
                "metrics": {
                    "impressions": 2200,
                    "open_rate": 41.5,
                    "clicks": 160,
                    "engagement_rate": 7.27,
                    "conversions": 8,
                },
                "performance_tier": "top-performer",
            }
        )
        self.assertEqual(item["document_id"], "post-fd-099")
        self.assertIn("data:synthetic", item["tags"])
        self.assertIn("channel:email", item["tags"])
        self.assertIn("open_rate=41.5%", item["content"])
        self.assertIn('Email Subject Line: "28-min first reply" (18 chars)', item["content"])

    def test_mental_model_honest_readiness_states(self) -> None:
        store = ContentMemoryStore(_make_settings())
        fake_client = MagicMock()
        fake_client.alist_mental_models = AsyncMock(
            return_value=SimpleNamespace(
                items=[
                    SimpleNamespace(
                        id="brand-voice",
                        name="Brand Voice",
                        content="Clear, friendly, practical.",
                        source_query="...",
                        last_refreshed_at="2026-12-17T10:00:00Z",
                        last_memory_seen_at="2026-12-17T09:59:00Z",
                        last_refresh_failed_at=None,
                        is_stale=False,
                    ),
                    SimpleNamespace(
                        id="what-performs",
                        name="What Performs",
                        content="",
                        source_query="...",
                        last_refreshed_at=None,
                        last_memory_seen_at=None,
                        last_refresh_failed_at=None,
                        is_stale=True,
                    ),
                    SimpleNamespace(
                        id="topic-coverage-and-gaps",
                        name="Topic Coverage and Gaps",
                        content="Older content",
                        source_query="...",
                        last_refreshed_at="2026-12-17T09:00:00Z",
                        last_memory_seen_at=None,
                        last_refresh_failed_at=None,
                        is_stale=True,
                    ),
                    SimpleNamespace(
                        id="audience-preferences",
                        name="Audience Preferences",
                        content=None,
                        source_query="...",
                        last_refreshed_at=None,
                        last_memory_seen_at=None,
                        last_refresh_failed_at="2026-12-17T10:05:00Z",
                        is_stale=True,
                    ),
                ]
            )
        )
        fake_client.aclose = AsyncMock()

        with patch.object(store, "_make_client", return_value=fake_client):
            states = store.get_mental_model_states()

        by_id = {s.id: s.status for s in states}
        self.assertEqual(by_id["brand-voice"], "ready")
        self.assertEqual(by_id["what-performs"], "pending_initial_build")
        self.assertEqual(by_id["topic-coverage-and-gaps"], "stale_needs_refresh")
        self.assertEqual(by_id["audience-preferences"], "refresh_failed")

    def test_recall_404_returns_empty_list(self) -> None:
        store = ContentMemoryStore(_make_settings())
        fake_client = MagicMock()
        fake_client.arecall = AsyncMock(side_effect=ApiException(status=404, reason="Not Found"))
        fake_client.aclose = AsyncMock()

        with patch.object(store, "_make_client", return_value=fake_client):
            self.assertEqual(store.recall("anything"), [])

    def test_recall_unreachable_raises_memory_service_error(self) -> None:
        store = ContentMemoryStore(_make_settings())
        fake_client = MagicMock()
        fake_client.arecall = AsyncMock(side_effect=aiohttp.ClientConnectionError("network down"))
        fake_client.aclose = AsyncMock()

        with patch.object(store, "_make_client", return_value=fake_client):
            with self.assertRaises(MemoryServiceError):
                store.recall("anything")


if __name__ == "__main__":
    unittest.main()
