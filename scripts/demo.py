"""Phase 7 Learning Curve Demo: run the same LinkedIn planning request at Interaction 1, 5, and 20."""

from __future__ import annotations

import json
import sys
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from contentmemory.agent import ContentMemoryAgent
from contentmemory.config import load_settings
from contentmemory.memory import ContentMemoryStore

DEMO_QUERY = "Plan next week's LinkedIn posts to get more demo sign-ups."
DATA_DIR = REPO_ROOT / "data"


def _ensure_stage_1_bank(base_settings: Any) -> str:
    """Provision an empty bank (0 retained memories) for Interaction 1."""
    bank_id = "flowdesk-demo-stage1"
    s1 = replace(base_settings, bank_id=bank_id)
    store1 = ContentMemoryStore(s1)
    store1.ensure_bank()
    return bank_id


def _ensure_stage_5_bank(base_settings: Any) -> str:
    """Provision a stage-5 bank with brand guide + 4 editor feedback items (no metrics history yet)."""
    bank_id = "flowdesk-demo-stage5"
    s5 = replace(base_settings, bank_id=bank_id)
    store5 = ContentMemoryStore(s5)
    store5.ensure_bank()

    brand = json.loads((DATA_DIR / "flowdesk_brand_guide.json").read_text(encoding="utf-8"))
    feedback = json.loads((DATA_DIR / "flowdesk_editor_feedback.json").read_text(encoding="utf-8"))

    store5.retain_brand_guideline(
        company=brand["company"],
        product_summary=brand["product_summary"],
        audience=brand["audience"],
        channels=brand["channels"],
        voice_rules=brand["voice_rules"],
        banned_phrases=brand["banned_phrases"],
        primary_goal=brand["primary_goal"],
        core_topics=brand["core_topics"],
        document_id=brand["document_id"],
        timestamp=brand["timestamp"],
        synthetic=True,
        retain_async=False,
    )
    fb_items = [store5.build_feedback_item(f) for f in feedback[:4]]
    store5.retain_batch(fb_items, retain_async=False)
    return bank_id


def run_learning_curve(query: str = DEMO_QUERY) -> dict[str, Any]:
    """Execute the exact same query across Interaction 1, 5, and 20 Hindsight banks."""
    settings = load_settings()

    stage1_bank = _ensure_stage_1_bank(settings)
    stage5_bank = _ensure_stage_5_bank(settings)
    stage20_bank = settings.bank_id  # Full 6-month FlowDesk bank

    stages = [
        ("Interaction 1 (Empty Bank — 0 Memories)", stage1_bank),
        ("Interaction 5 (Brand Voice + 4 Editor Feedback Items)", stage5_bank),
        ("Interaction 20 (Full 6-Month History, Decisions & Lessons)", stage20_bank),
    ]

    results: list[dict[str, Any]] = []
    for idx, (label, bank_id) in enumerate(stages):
        if idx > 0:
            # Small pause to stay friendly to Groq's 8,000 TPM on-demand quota
            time.sleep(8.0)
        stage_settings = replace(settings, bank_id=bank_id)
        posts_path = (DATA_DIR / "flowdesk_posts.json") if bank_id == settings.bank_id else None
        agent = ContentMemoryAgent(stage_settings, posts_path=posts_path)
        res = agent.run(query, memory_enabled=True)
        results.append(
            {
                "stage": label,
                "bank_id": bank_id,
                "mode": res.mode,
                "empty_bank": res.empty_bank,
                "recalled_count": len(res.recalled_memories),
                "mental_models_used": res.mental_models_used,
                "warnings": res.warnings,
                "recalled_preview": [
                    {
                        "document_id": m.document_id,
                        "type": m.memory_type,
                        "date": (m.occurred_start or "")[:10],
                        "text": m.text[:220],
                    }
                    for m in res.recalled_memories[:5]
                ],
                "answer": res.answer,
            }
        )

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "query": query,
        "model": settings.groq_model,
        "stages": results,
    }
    out_path = DATA_DIR / "learning_curve_run.json"
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    print(f"=== Phase 7: Learning Curve Demo ===\nQuery: {DEMO_QUERY!r}\n")
    payload = run_learning_curve(DEMO_QUERY)
    for stage in payload["stages"]:
        print("=" * 72)
        print(f"{stage['stage']} | bank={stage['bank_id']}")
        print(
            f"mode={stage['mode']} | empty_bank={stage['empty_bank']} | "
            f"recalled={stage['recalled_count']} | mental_models={stage['mental_models_used']}"
        )
        if stage["recalled_preview"]:
            print("Sample recalled memories:")
            for m in stage["recalled_preview"][:3]:
                print(f"  - [{m['type']} | {m['document_id']}] {m['text'][:140]}")
        print("\nAnswer:")
        print(stage["answer"])
        print()
    print(f"Saved live run snapshot to {DATA_DIR / 'learning_curve_run.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
