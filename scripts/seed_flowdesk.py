"""Idempotent seeding script to load FlowDesk's 6-month synthetic history into Hindsight."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from contentmemory.config import load_settings
from contentmemory.memory import ContentMemoryStore

DATA_DIR = REPO_ROOT / "data"


def _chunked(items: list[dict[str, Any]], size: int) -> list[list[dict[str, Any]]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def main() -> int:
    settings = load_settings()
    store = ContentMemoryStore(settings)

    brand = json.loads((DATA_DIR / "flowdesk_brand_guide.json").read_text(encoding="utf-8"))
    posts = json.loads((DATA_DIR / "flowdesk_posts.json").read_text(encoding="utf-8"))
    feedback = json.loads((DATA_DIR / "flowdesk_editor_feedback.json").read_text(encoding="utf-8"))
    extra = json.loads((DATA_DIR / "flowdesk_decisions_and_comments.json").read_text(encoding="utf-8"))

    print(f"Seeding Hindsight bank '{store.bank_id}' (idempotent via deterministic document_ids)...")
    bank_info = store.ensure_bank()
    print(f"[1/5 Bank Ready] config_applied={bank_info['config_applied']}")

    bg_res = store.retain_brand_guideline(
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
    print(f"[2/5 Brand Guide] doc={bg_res.document_id}, status={bg_res.learned_status}")

    # Seed posts in batches of 20
    post_items = [store.build_post_item(p) for p in posts]
    total_posts = 0
    for batch_idx, chunk in enumerate(_chunked(post_items, 20), start=1):
        res = store.retain_batch(chunk, retain_async=False)
        total_posts += res.items_count
        print(f"  [3/5 Posts Batch {batch_idx}] retained {res.items_count} items")

    # Seed editor feedback in batches of 15
    fb_items = [store.build_feedback_item(f) for f in feedback]
    total_fb = 0
    for batch_idx, chunk in enumerate(_chunked(fb_items, 15), start=1):
        res = store.retain_batch(chunk, retain_async=False)
        total_fb += res.items_count
        print(f"  [4/5 Feedback Batch {batch_idx}] retained {res.items_count} items")

    # Seed campaign decisions & audience comments
    for d in extra["decisions"]:
        store.retain_campaign_decision(
            decision_id=d["decision_id"],
            decided_at=d["decided_at"],
            title=d["title"],
            rationale=d["rationale"],
            channel=d["channel"],
            topic=d["topic"],
            synthetic=True,
            retain_async=False,
        )
    for c in extra["comments"]:
        store.retain_audience_comment(
            comment_id=c["comment_id"],
            commented_at=c["commented_at"],
            channel=c["channel"],
            persona=c["persona"],
            topic=c["topic"],
            comment_text=c["comment_text"],
            synthetic=True,
            retain_async=False,
        )
    print(
        f"[4/5 Decisions & Comments] retained {len(extra['decisions'])} decisions + "
        f"{len(extra['comments'])} comments"
    )

    # Refresh all 4 mental models and poll honestly
    op_map = store.refresh_mental_models(mode="full")
    print(f"[5/5 Mental Model Refresh Queued] {op_map}")
    op_states = store.wait_for_operations(list(op_map.values()), timeout_seconds=120.0, poll_interval=2.5)
    for op_id, state in op_states.items():
        print(f"  - op={op_id} ({state.mental_model_id}): status={state.status}")

    mm_states = store.get_mental_model_states()
    for mm in mm_states:
        print(f"  - mental_model={mm.id} [{mm.status}] last_refreshed={mm.last_refreshed_at}")

    docs_summary = store.list_documents_summary(limit=10)
    print(
        f"\nSeed complete! posts={total_posts}, feedback={total_fb}, "
        f"total_bank_documents={docs_summary['total']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
