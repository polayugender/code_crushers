"""Self-scoring prediction tracking, channel median baselines, and hit/miss evaluation."""

from __future__ import annotations

import json
import statistics
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from contentmemory.config import REPO_ROOT

DEFAULT_POSTS_PATH = REPO_ROOT / "data" / "flowdesk_posts.json"
DEFAULT_LEDGER_PATH = REPO_ROOT / "data" / "predictions_ledger.json"

CHANNEL_PRIMARY_METRIC: dict[str, tuple[str, str]] = {
    "linkedin": ("engagement_rate", "% engagement rate"),
    "email": ("open_rate", "% open rate"),
    "blog": ("conversions", "demo sign-ups"),
}


@dataclass
class PredictionRecord:
    """One recorded recommendation prediction and its eventual real-world evaluation."""

    prediction_id: str
    created_at: str
    channel: str
    format: str
    topic: str
    persona: str
    title_or_angle: str
    metric_name: str
    channel_median: float
    target_value: float
    statement: str
    evidence_doc_ids: list[str] = field(default_factory=list)
    evidence_summary: str = ""
    status: Literal["pending", "hit", "miss"] = "pending"
    actual_value: float | None = None
    evaluated_at: str | None = None
    linked_post_id: str | None = None
    lesson: str | None = None
    synthetic: bool = False


def compute_channel_medians(posts: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Compute real median metrics per channel directly from historical post records."""
    grouped: dict[str, dict[str, list[float]]] = {}
    for p in posts:
        ch = str(p.get("channel", "")).lower().strip()
        if not ch:
            continue
        metrics = p.get("metrics", {})
        bucket = grouped.setdefault(
            ch, {"impressions": [], "open_rate": [], "clicks": [], "engagement_rate": [], "conversions": []}
        )
        for key in bucket:
            val = metrics.get(key)
            if val is not None:
                try:
                    bucket[key].append(float(val))
                except (TypeError, ValueError):
                    pass

    medians: dict[str, dict[str, float]] = {}
    for ch, metric_lists in grouped.items():
        ch_meds: dict[str, float] = {}
        for key, vals in metric_lists.items():
            if vals:
                ch_meds[key] = round(float(statistics.median(vals)), 2)
        medians[ch] = ch_meds
    return medians


def load_posts_for_baselines(posts_path: Path | None = None) -> list[dict[str, Any]]:
    path = posts_path or DEFAULT_POSTS_PATH
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


def load_ledger(ledger_path: Path | None = None) -> list[PredictionRecord]:
    path = ledger_path or DEFAULT_LEDGER_PATH
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [PredictionRecord(**item) for item in raw]
    except (OSError, json.JSONDecodeError, TypeError):
        return []


def save_ledger(records: list[PredictionRecord], ledger_path: Path | None = None) -> None:
    path = ledger_path or DEFAULT_LEDGER_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([asdict(r) for r in records], indent=2), encoding="utf-8")


def create_prediction_record(
    *,
    channel: str,
    format_name: str,
    topic: str,
    persona: str,
    title_or_angle: str,
    medians: dict[str, dict[str, float]],
    metric_name: str | None = None,
    target_value: float | None = None,
    statement: str | None = None,
    evidence_doc_ids: list[str] | None = None,
    evidence_summary: str = "",
    prediction_id: str | None = None,
    synthetic: bool = False,
) -> PredictionRecord:
    """Construct a PredictionRecord anchored to the computed channel median."""
    ch = channel.lower().strip()
    default_metric, unit_label = CHANNEL_PRIMARY_METRIC.get(ch, ("conversions", "demo sign-ups"))
    chosen_metric = metric_name or default_metric
    ch_median = float(medians.get(ch, {}).get(chosen_metric, 0.0))

    if target_value is None:
        # Target beats the channel median cleanly (minimum +0.2 for %, +1 for count)
        if chosen_metric == "conversions":
            target_value = round(ch_median + 1.0, 2)
        else:
            target_value = round(max(ch_median * 1.1, ch_median + 0.3), 2)

    if not statement:
        statement = (
            f"{ch.title()} {format_name} on '{topic}' for {persona} will beat our "
            f"{ch} median {chosen_metric} ({ch_median} -> target >= {target_value} {unit_label})."
        )

    pid = prediction_id or f"pred-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
    return PredictionRecord(
        prediction_id=pid,
        created_at=datetime.now(timezone.utc).isoformat(),
        channel=ch,
        format=format_name.strip().lower(),
        topic=topic.strip(),
        persona=persona.strip(),
        title_or_angle=title_or_angle.strip(),
        metric_name=chosen_metric,
        channel_median=ch_median,
        target_value=round(float(target_value), 2),
        statement=statement.strip(),
        evidence_doc_ids=list(evidence_doc_ids or []),
        evidence_summary=evidence_summary.strip(),
        status="pending",
        synthetic=synthetic,
    )


def evaluate_prediction(
    record: PredictionRecord,
    *,
    actual_value: float,
    linked_post_id: str | None = None,
    notes: str = "",
) -> PredictionRecord:
    """Compare actual logged metric against prediction target & channel median honestly."""
    actual = round(float(actual_value), 2)
    beats_median = actual > record.channel_median if record.channel_median > 0 else True
    meets_target = actual >= record.target_value
    outcome: Literal["hit", "miss"] = "hit" if (meets_target and beats_median) else "miss"

    delta_vs_median = round(actual - record.channel_median, 2)
    sign = "+" if delta_vs_median >= 0 else ""

    if outcome == "hit":
        lesson = (
            f"HIT: {record.channel} {record.format} on '{record.topic}' ({record.persona}) achieved "
            f"{record.metric_name}={actual} vs target >= {record.target_value} "
            f"(median {record.channel_median}, {sign}{delta_vs_median}). "
            f"Validates repeating this format/persona pairing. {notes}".strip()
        )
    else:
        lesson = (
            f"MISS: {record.channel} {record.format} on '{record.topic}' ({record.persona}) only reached "
            f"{record.metric_name}={actual} vs target >= {record.target_value} "
            f"(median {record.channel_median}, {sign}{delta_vs_median}). "
            f"Review hook, subject length, timing, or angle before repeating. {notes}".strip()
        )

    record.status = outcome
    record.actual_value = actual
    record.evaluated_at = datetime.now(timezone.utc).isoformat()
    record.linked_post_id = linked_post_id
    record.lesson = lesson
    return record


def compute_scorecard(records: list[PredictionRecord]) -> dict[str, Any]:
    """Compute honest hit/miss rate and chronological hit-rate curve."""
    evaluated = [r for r in records if r.status in {"hit", "miss"}]
    evaluated.sort(key=lambda r: r.evaluated_at or r.created_at)

    hits = sum(1 for r in evaluated if r.status == "hit")
    misses = sum(1 for r in evaluated if r.status == "miss")
    pending = sum(1 for r in records if r.status == "pending")
    hit_rate = round((hits / len(evaluated)) * 100.0, 1) if evaluated else None

    timeline: list[dict[str, Any]] = []
    running_hits = 0
    for idx, rec in enumerate(evaluated, start=1):
        if rec.status == "hit":
            running_hits += 1
        timeline.append(
            {
                "step": idx,
                "prediction_id": rec.prediction_id,
                "channel": rec.channel,
                "status": rec.status,
                "actual": rec.actual_value,
                "target": rec.target_value,
                "median": rec.channel_median,
                "cumulative_hit_rate_pct": round((running_hits / idx) * 100.0, 1),
            }
        )

    return {
        "total": len(records),
        "evaluated": len(evaluated),
        "pending": pending,
        "hits": hits,
        "misses": misses,
        "hit_rate_pct": hit_rate,
        "timeline": timeline,
    }
