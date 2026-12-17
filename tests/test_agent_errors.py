"""Unit tests for ContentMemoryAgent error handling, tool validation, rate limits, timeouts, and fallbacks."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import groq
import httpx

from contentmemory.agent import AgentConfigurationError, ContentMemoryAgent, _extract_prediction_candidate
from contentmemory.config import Settings
from contentmemory.memory import MemoryServiceError, RecalledMemory, ReflectOutcome


def _settings(model: str = "openai/gpt-oss-120b") -> Settings:
    return Settings(
        hindsight_api_url="https://api.hindsight.ai",
        hindsight_api_key="hsk_dummy",
        groq_api_key="gsk_dummy",
        groq_model=model,
        bank_id="flowdesk-test",
        template_path=REPO_ROOT / "agent" / "content-strategist" / "bank-template.json",
    )


def _mock_store(total_docs: int = 10, unreachable: bool = False) -> MagicMock:
    store = MagicMock()
    store.bank_id = "flowdesk-test"
    if unreachable:
        store.list_documents_summary.side_effect = MemoryServiceError("Hindsight down")
        store.recall.side_effect = MemoryServiceError("Hindsight down")
        store.reflect.side_effect = MemoryServiceError("Hindsight down")
    else:
        store.list_documents_summary.return_value = {"total": total_docs, "items": []}
        store.recall.return_value = [
            RecalledMemory(
                id="m1",
                text="LinkedIn how-to posts averaged 4.72% engagement.",
                memory_type="world",
                document_id="post-fd-080",
                context="published-linkedin-post",
                occurred_start="2026-12-15T16:00:00Z",
                mentioned_at=None,
                tags=["kind:post", "channel:linkedin"],
                metadata={},
            )
        ]
        store.reflect.return_value = ReflectOutcome(
            text="Focus on customer retention for Arjun.",
            memories_used=[],
            mental_models_used=[{"id": "what-performs"}],
            directives_applied=[{"name": "no-unflagged-recent-repeats"}],
            empty_bank=(total_docs == 0),
        )
    return store


class _DummyGroqClient:
    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.chat = self
        self.completions = self

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _msg(content: str = "", tool_calls: list[Any] | None = None) -> Any:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls or []))])


def _tc(tc_id: str, name: str, args: str) -> Any:
    return SimpleNamespace(id=tc_id, function=SimpleNamespace(name=name, arguments=args))


class TestAgentResilience(unittest.TestCase):
    def test_retired_qwen_model_is_blocked(self) -> None:
        with self.assertRaises(AgentConfigurationError):
            ContentMemoryAgent(_settings(model="qwen/qwen3-32b"), store=_mock_store(), groq_client=MagicMock())

    def test_empty_bank_returns_baseline_mode(self) -> None:
        client = _DummyGroqClient([_msg("Baseline plan — memory bank is empty.")])
        agent = ContentMemoryAgent(_settings(), store=_mock_store(total_docs=0), groq_client=client)
        res = agent.run("Plan next week", memory_enabled=True)
        self.assertEqual(res.mode, "empty_bank_baseline")
        self.assertTrue(res.empty_bank)
        self.assertIsNone(res.prediction_candidate)

    def test_hindsight_unreachable_falls_back_honestly(self) -> None:
        client = _DummyGroqClient([_msg("Memory service unreachable; cautious general advice.")])
        agent = ContentMemoryAgent(_settings(), store=_mock_store(unreachable=True), groq_client=client)
        res = agent.run("Plan next week", memory_enabled=True)
        self.assertEqual(res.mode, "hindsight_unreachable_fallback")
        self.assertTrue(res.memory_unavailable)

    def test_tool_validation_errors_trigger_plain_fallback_after_limit(self) -> None:
        bad1 = _msg(tool_calls=[_tc("1", "recall_content_memory", '{"bad_arg": 1}')])
        bad2 = _msg(tool_calls=[_tc("2", "unknown_tool", "{}")])
        bad3 = _msg(tool_calls=[_tc("3", "recall_content_memory", "{bad json")])
        fallback_msg = _msg("Recovered plan via plain fallback.")

        client = _DummyGroqClient([bad1, bad2, bad3, fallback_msg])
        agent = ContentMemoryAgent(_settings(), store=_mock_store(), groq_client=client, max_tool_errors=2)
        res = agent.run("Plan LinkedIn", memory_enabled=True)
        self.assertEqual(res.mode, "memory_plain_fallback")
        self.assertTrue(res.fallback_triggered)
        self.assertEqual(len(res.tool_calls_log), 3)
        self.assertNotIn("tools", client.calls[-1])

    def test_groq_bad_request_triggers_plain_fallback(self) -> None:
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        resp = httpx.Response(400, request=req)
        err = groq.BadRequestError("tool_use_failed", response=resp, body={})
        client = _DummyGroqClient([err, _msg("Plain non-tool response.")])
        agent = ContentMemoryAgent(_settings(), store=_mock_store(), groq_client=client)
        res = agent.run("Plan LinkedIn", memory_enabled=True)
        self.assertEqual(res.mode, "memory_plain_fallback")
        self.assertTrue(res.fallback_triggered)

    def test_rate_limit_retries_and_succeeds(self) -> None:
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        resp = httpx.Response(429, request=req, headers={"retry-after": "0.01"})
        rl = groq.RateLimitError("rate limited", response=resp, body={})
        client = _DummyGroqClient([rl, _msg("Generic memory-off plan")])
        agent = ContentMemoryAgent(_settings(), store=_mock_store(), groq_client=client, max_api_retries=2)
        with patch("contentmemory.agent.time.sleep", return_value=None):
            res = agent.run("Plan LinkedIn", memory_enabled=False)
        self.assertEqual(res.mode, "memory_off_plain")
        self.assertEqual(len(client.calls), 2)

    def test_timeout_raises_after_bounded_retries(self) -> None:
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        to = groq.APITimeoutError(request=req)
        client = _DummyGroqClient([to, to])
        agent = ContentMemoryAgent(_settings(), store=_mock_store(), groq_client=client, max_api_retries=1)
        with patch("contentmemory.agent.time.sleep", return_value=None):
            with self.assertRaises(RuntimeError):
                agent.run("Plan LinkedIn", memory_enabled=True)

    def test_extract_prediction_candidate_strips_fenced_json(self) -> None:
        raw = (
            "Recommended plan here.\n\n"
            "```prediction-json\n"
            '{"channel": "linkedin", "format": "how-to", "topic": "customer retention", '
            '"persona": "Arjun", "title_or_angle": "SLA cost", "metric_name": "engagement_rate", '
            '"target_value": 4.5, "statement": "Beat 3.82% median"}\n'
            "```"
        )
        clean, pred = _extract_prediction_candidate(raw)
        self.assertEqual(clean, "Recommended plan here.")
        assert pred is not None
        self.assertEqual(pred["channel"], "linkedin")
        self.assertEqual(pred["target_value"], 4.5)


if __name__ == "__main__":
    unittest.main()
