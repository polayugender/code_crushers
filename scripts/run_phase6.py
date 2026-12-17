"""Phase 6 demo: self-scoring predictions against channel medians, scoring 1 HIT and 1 MISS, and retaining lessons."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from contentmemory.agent import ContentMemoryAgent
from contentmemory.config import load_settings
from contentmemory.memory import ContentMemoryStore
from contentmemory.predictions import (
    compute_channel_medians,
    compute_scorecard,
    create_prediction_record,
    evaluate_prediction,
    load_posts_for_baselines,
    save_ledger,
)


def main() -> int:
    settings = load_settings()
    store = ContentMemoryStore(settings)
    agent = ContentMemoryAgent(settings, store=store, posts_path=REPO_ROOT / "data" / "flowdesk_posts.json")

    posts = load_posts_for_baselines()
    medians = compute_channel_medians(posts)
    print("=== Phase 6: Self-Scoring Predictions & Honest Hit/Miss Demo ===")
    print("Computed FlowDesk Channel Medians:")
    for ch in ("linkedin", "email", "blog"):
        print(f"  - {ch}: {medians.get(ch, {})}")

    # 1. Recommendation 1 (LinkedIn) -> will become a HIT
    q_li = (
        "Recommend one LinkedIn post for next week targeting Arjun on customer retention, "
        "and predict its engagement_rate against our LinkedIn median."
    )
    res_li = agent.run(q_li, memory_enabled=True)
    cand_li = res_li.prediction_candidate or {}
    li_median = medians["linkedin"]["engagement_rate"]
    li_target = float(cand_li.get("target_value") or round(li_median * 1.15, 2))
    if li_target <= li_median:
        li_target = round(li_median + 0.5, 2)

    pred_hit = create_prediction_record(
        prediction_id="pred-demo-hit-001",
        channel="linkedin",
        format_name=str(cand_li.get("format") or "how-to"),
        topic=str(cand_li.get("topic") or "customer retention"),
        persona=str(cand_li.get("persona") or "Arjun"),
        title_or_angle=str(cand_li.get("title_or_angle") or "How refund delays silently erode SMB renewals"),
        medians=medians,
        metric_name="engagement_rate",
        target_value=li_target,
        statement=str(
            cand_li.get("statement")
            or f"LinkedIn how-to on customer retention for Arjun will beat our LinkedIn median engagement ({li_median}% -> target >= {li_target}%)."
        ),
        evidence_doc_ids=[m.document_id for m in res_li.recalled_memories if m.document_id][:5],
        evidence_summary="; ".join(
            [m.document_id for m in res_li.recalled_memories if m.document_id][:5]
        ) or "Hindsight mental models",
        synthetic=True,
    )
    store.retain_prediction(
        prediction_id=pred_hit.prediction_id,
        created_at=pred_hit.created_at,
        channel=pred_hit.channel,
        topic=pred_hit.topic,
        format_name=pred_hit.format,
        persona=pred_hit.persona,
        statement=pred_hit.statement,
        metric_name=pred_hit.metric_name,
        channel_median=pred_hit.channel_median,
        target_value=pred_hit.target_value,
        evidence_summary=pred_hit.evidence_summary,
        synthetic=True,
        retain_async=False,
    )
    print(f"\n[Prediction 1 Recorded] {pred_hit.prediction_id}: {pred_hit.statement}")

    # 2. Recommendation 2 (Email) -> will become a MISS
    q_em = (
        "Recommend one email newsletter for next week targeting Priya on support automation, "
        "and predict its open_rate against our Email median."
    )
    res_em = agent.run(q_em, memory_enabled=True)
    cand_em = res_em.prediction_candidate or {}
    em_median = medians["email"]["open_rate"]
    em_target = float(cand_em.get("target_value") or round(em_median + 3.0, 2))
    if em_target <= em_median:
        em_target = round(em_median + 3.0, 2)

    pred_miss = create_prediction_record(
        prediction_id="pred-demo-miss-002",
        channel="email",
        format_name=str(cand_em.get("format") or "teardown"),
        topic=str(cand_em.get("topic") or "support automation"),
        persona=str(cand_em.get("persona") or "Priya"),
        title_or_angle=str(cand_em.get("title_or_angle") or "2 automations that save 5h/week"),
        medians=medians,
        metric_name="open_rate",
        target_value=em_target,
        statement=str(
            cand_em.get("statement")
            or f"Email teardown on support automation for Priya will beat our Email median open rate ({em_median}% -> target >= {em_target}%)."
        ),
        evidence_doc_ids=[m.document_id for m in res_em.recalled_memories if m.document_id][:5],
        evidence_summary="; ".join(
            [m.document_id for m in res_em.recalled_memories if m.document_id][:5]
        ) or "Hindsight mental models",
        synthetic=True,
    )
    store.retain_prediction(
        prediction_id=pred_miss.prediction_id,
        created_at=pred_miss.created_at,
        channel=pred_miss.channel,
        topic=pred_miss.topic,
        format_name=pred_miss.format,
        persona=pred_miss.persona,
        statement=pred_miss.statement,
        metric_name=pred_miss.metric_name,
        channel_median=pred_miss.channel_median,
        target_value=pred_miss.target_value,
        evidence_summary=pred_miss.evidence_summary,
        synthetic=True,
        retain_async=False,
    )
    print(f"[Prediction 2 Recorded] {pred_miss.prediction_id}: {pred_miss.statement}")

    # 3. Log real results: 1 HIT + 1 MISS
    actual_li = round(max(li_target + 0.6, 5.3), 2)
    evaluate_prediction(
        pred_hit,
        actual_value=actual_li,
        linked_post_id="fd-live-demo-081",
        notes="Concrete SLA breach hook + 3-step retention checklist earned 10 demo sign-ups.",
    )
    store.retain_lesson(
        prediction_id=pred_hit.prediction_id,
        evaluated_at=pred_hit.evaluated_at or "",
        channel=pred_hit.channel,
        topic=pred_hit.topic,
        outcome="hit",
        metric_name=pred_hit.metric_name,
        channel_median=pred_hit.channel_median,
        target_value=pred_hit.target_value,
        actual_value=actual_li,
        lesson_text=pred_hit.lesson or "",
        linked_post_id=pred_hit.linked_post_id,
        synthetic=True,
        retain_async=False,
    )

    actual_em = round(max(em_median - 9.0, 22.5), 1)
    evaluate_prediction(
        pred_miss,
        actual_value=actual_em,
        linked_post_id="fd-live-demo-082",
        notes="A 63-char subject line slipped through review, repeating the long-subject open-rate drop.",
    )
    store.retain_lesson(
        prediction_id=pred_miss.prediction_id,
        evaluated_at=pred_miss.evaluated_at or "",
        channel=pred_miss.channel,
        topic=pred_miss.topic,
        outcome="miss",
        metric_name=pred_miss.metric_name,
        channel_median=pred_miss.channel_median,
        target_value=pred_miss.target_value,
        actual_value=actual_em,
        lesson_text=pred_miss.lesson or "",
        linked_post_id=pred_miss.linked_post_id,
        synthetic=True,
        retain_async=False,
    )

    ledger = [pred_hit, pred_miss]
    save_ledger(ledger)
    scorecard = compute_scorecard(ledger)

    print("\n=== Scorecard Summary ===")
    print(
        f"Evaluated: {scorecard['evaluated']} | Hits: {scorecard['hits']} | "
        f"Misses: {scorecard['misses']} | Hit Rate: {scorecard['hit_rate_pct']}%"
    )
    for rec in ledger:
        print(f"  - [{rec.status.upper()}] {rec.prediction_id}: actual={rec.actual_value} vs target>={rec.target_value} (median={rec.channel_median})")
        print(f"    Lesson: {rec.lesson}")

    # 4. Confirm lessons are searchable in Hindsight
    recalled_lessons = store.recall("Prediction Outcome Lesson", tags=["kind:lesson"], budget="low")
    print(f"\n[Hindsight Lesson Recall Check] Found {len(recalled_lessons)} lesson memories:")
    for item in recalled_lessons[:4]:
        print(f"  - [{item.document_id}] {item.text}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
