"""Phase 3 runner: verify Groq (openai/gpt-oss-120b) agent planning, drafting, empty-bank handling, failed tool-call fallback, and CSV resilience."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from contentmemory.agent import ContentMemoryAgent
from contentmemory.config import load_settings
from contentmemory.ingestion import parse_posts_csv
from contentmemory.memory import ContentMemoryStore


class FaultInjectingGroqClient:
    """Test wrapper that forces invalid tool calls first, then delegates plain fallback to real Groq."""

    def __init__(self, real_groq_client: Any) -> None:
        self._real = real_groq_client
        self.calls = 0
        self.chat = self
        self.completions = self

    def create(self, **kwargs: Any) -> Any:
        self.calls += 1
        if "tools" in kwargs and self.calls <= 3:
            # Force invalid tool arguments (missing required query / unknown arg / bad JSON)
            bad_args = [
                '{"channel": "linkedin", "unexpected_field": 123}',
                '{"query": "x"}',  # fails min_length=3
                '{malformed json',
            ][self.calls - 1]
            fake_tc = SimpleNamespace(
                id=f"call_bad_{self.calls}",
                function=SimpleNamespace(
                    name="recall_content_memory",
                    arguments=bad_args,
                ),
            )
            fake_msg = SimpleNamespace(content="", tool_calls=[fake_tc])
            return SimpleNamespace(choices=[SimpleNamespace(message=fake_msg)])

        return self._real.chat.completions.create(**kwargs)


def main() -> int:
    settings = load_settings()
    print(f"=== Phase 3: ContentMemoryAgent (model={settings.groq_model}, bank={settings.bank_id}) ===")

    # 1. Live FlowDesk Planning Query
    agent = ContentMemoryAgent(settings)
    plan_query = "What should we publish next week on LinkedIn, and why?"
    print(f"\n[Test 1/4: Live Planning] Query: {plan_query!r}")
    plan_res = agent.run(plan_query, memory_enabled=True)
    print(
        f"mode={plan_res.mode}, model={plan_res.model}, "
        f"recalled={len(plan_res.recalled_memories)}, "
        f"mental_models={plan_res.mental_models_used}, "
        f"fallback={plan_res.fallback_triggered}, warnings={plan_res.warnings}"
    )
    print(f"tool_calls_log={plan_res.tool_calls_log}")
    print("\n--- Agent Answer (Test 1) ---")
    print(plan_res.answer)

    # 2. Live FlowDesk Drafting Query
    draft_query = (
        "Draft a LinkedIn post on customer retention for FlowDesk using a concrete 3-step takeaway "
        "in our clear, friendly, practical brand voice (no hype/buzzwords)."
    )
    print(f"\n[Test 2/4: Live Draft] Query: {draft_query!r}")
    draft_res = agent.run(draft_query, memory_enabled=True)
    print(
        f"mode={draft_res.mode}, recalled={len(draft_res.recalled_memories)}, "
        f"tool_calls={len(draft_res.tool_calls_log)}, warnings={draft_res.warnings}"
    )
    print("\n--- Agent Draft (Test 2) ---")
    print(draft_res.answer)

    # 3. Empty Memory Bank Test
    empty_settings = replace(settings, bank_id="flowdesk-empty-phase3-test")
    empty_agent = ContentMemoryAgent(empty_settings)
    print(f"\n[Test 3/4: Empty Memory Bank] bank_id={empty_settings.bank_id}")
    empty_res = empty_agent.run("What should we publish next week on LinkedIn, and why?", memory_enabled=True)
    print(
        f"mode={empty_res.mode}, empty_bank={empty_res.empty_bank}, "
        f"recalled={len(empty_res.recalled_memories)}, warnings={empty_res.warnings}"
    )
    print("\n--- Empty Bank Answer (Test 3) ---")
    print(empty_res.answer)

    # 4. Failed Tool Call -> Bounded Retry -> Plain Non-Tool Fallback Test
    print("\n[Test 4/4: Failed Tool Call -> Retry -> Plain Fallback]")
    faulty_client = FaultInjectingGroqClient(agent.client)
    resilient_agent = ContentMemoryAgent(
        settings,
        store=ContentMemoryStore(settings),
        groq_client=faulty_client,
        max_tool_errors=2,
    )
    fallback_res = resilient_agent.run(
        "What should we publish next week on LinkedIn, and why?",
        memory_enabled=True,
    )
    print(
        f"mode={fallback_res.mode}, fallback_triggered={fallback_res.fallback_triggered}, "
        f"recalled={len(fallback_res.recalled_memories)}, warnings={fallback_res.warnings}"
    )
    print("tool_calls_log:")
    for entry in fallback_res.tool_calls_log:
        print(f"  - {entry}")
    print("\n--- Fallback Answer (Test 4) ---")
    print(fallback_res.answer)

    # Bonus quick check: CSV bad rows + duplicate detection
    sample_csv = (
        "post_id,channel,format,topic,persona,published_at,title,summary,impressions,clicks,engagement_rate,conversions\n"
        "csv-1,linkedin,how-to,customer retention,support manager,2026-12-01,Good Row,Valid summary,1500,80,4.2,3\n"
        "csv-1,linkedin,how-to,customer retention,support manager,2026-12-01,Good Row,Duplicate ID,1500,80,4.2,3\n"
        "csv-bad,tiktok,how-to,customer retention,support manager,not-a-date,Bad Row,Invalid channel and date,abc,10,-1,2\n"
    )
    csv_res = parse_posts_csv(sample_csv)
    print(
        f"\n[Bonus Check: CSV Resilience] valid={len(csv_res.valid_rows)}, "
        f"duplicates={len(csv_res.duplicates)}, errors={len(csv_res.errors)}"
    )
    for err in csv_res.errors:
        print(f"  - row {err.row_number} error: {err.reason}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
