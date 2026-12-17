"""Phase 2 runner: provision FlowDesk memory bank, retain synthetic samples, refresh mental models, and run recall + reflect."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from contentmemory.config import load_settings
from contentmemory.memory import ContentMemoryStore


def main() -> int:
    settings = load_settings()
    store = ContentMemoryStore(settings)

    sample_path = REPO_ROOT / "data" / "phase2_sample.json"
    sample = json.loads(sample_path.read_text(encoding="utf-8"))

    print(f"=== Phase 2: FlowDesk Memory Bank ({store.bank_id}) ===")

    # 1. Provision bank from agent/content-strategist/bank-template.json
    bank_info = store.ensure_bank()
    print(
        f"\n[1/5 Bank Provisioned] config_applied={bank_info['config_applied']}, "
        f"mental_models_created={bank_info['mental_models_created']}, "
        f"mental_models_updated={bank_info['mental_models_updated']}, "
        f"directives_created={bank_info['directives_created']}, "
        f"directives_updated={bank_info['directives_updated']}"
    )

    # 2. Retain brand guideline + 5 synthetic posts + 3 synthetic editor feedback items
    bg = sample["brand_guideline"]
    bg_res = store.retain_brand_guideline(
        company=bg["company"],
        product_summary=bg["product_summary"],
        audience=bg["audience"],
        channels=bg["channels"],
        voice_rules=bg["voice_rules"],
        banned_phrases=bg["banned_phrases"],
        primary_goal=bg["primary_goal"],
        core_topics=bg["core_topics"],
        document_id=bg["document_id"],
        timestamp=bg["timestamp"],
        synthetic=bg["synthetic"],
        retain_async=False,
    )
    print(f"\n[2/5 Retained Brand Guideline] doc={bg_res.document_id}, status={bg_res.learned_status}")

    batch_items = [store.build_post_item(p) for p in sample["posts"]] + [
        store.build_feedback_item(f) for f in sample["editor_feedback"]
    ]
    batch_res = store.retain_batch(batch_items, retain_async=False)
    print(
        f"[2/5 Retained Sample Batch] items={batch_res.items_count} "
        f"(5 synthetic posts + 3 synthetic editor feedback), status={batch_res.learned_status}"
    )

    # 3. Trigger mental model refresh and wait for background jobs (with honest status)
    op_map = store.refresh_mental_models(mode="full")
    print(f"\n[3/5 Mental Model Refresh Queued] {len(op_map)} operations: {op_map}")
    op_states = store.wait_for_operations(list(op_map.values()), timeout_seconds=90.0, poll_interval=2.0)
    for op_id, state in op_states.items():
        print(f"  - op={op_id} ({state.mental_model_id}): status={state.status}")

    mm_states = store.get_mental_model_states()
    print("\n[Mental Model Readiness]")
    for mm in mm_states:
        preview = (mm.content or "").strip().splitlines()[0] if mm.content else "(not ready yet)"
        print(f"  - {mm.id} [{mm.status}] last_refreshed={mm.last_refreshed_at} -> {preview[:120]}")

    # 4. Run one RECALL
    recall_query = (
        "What content formats performed best for FlowDesk demo sign-ups and LinkedIn engagement, "
        "and what did editors say about voice and openings?"
    )
    recalled = store.recall(recall_query, budget="mid")
    print(f"\n[4/5 Recall] Query: {recall_query}")
    print(f"Returned {len(recalled)} memories:")
    for i, mem in enumerate(recalled[:8], start=1):
        print(f"  {i}. [{mem.memory_type} | doc={mem.document_id} | tags={mem.tags}] {mem.text}")

    # 5. Run one REFLECT
    reflect_query = (
        "What should FlowDesk publish next week across LinkedIn, blog, or email to drive demo sign-ups, "
        "and why? Make sure to flag any topic covered recently."
    )
    reflection = store.reflect(reflect_query, budget="mid", include_facts=True)
    print(f"\n[5/5 Reflect] Query: {reflect_query}\n")
    print(reflection.text)
    print(
        f"\n[Reflect Provenance] memories_used={len(reflection.memories_used)}, "
        f"mental_models_used={len(reflection.mental_models_used)}, "
        f"directives_applied={len(reflection.directives_applied)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
