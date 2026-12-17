"""Hindsight memory layer for ContentMemory.

Handles bank template provisioning, structured retain operations, multi-strategy recall,
disposition-aware reflect, mental model status/refresh, and honest background operation tracking.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import aiohttp
from hindsight_client import Hindsight
from hindsight_client_api.api.bank_templates_api import BankTemplatesApi
from hindsight_client_api.exceptions import ApiException
from hindsight_client_api.models.bank_template_manifest import BankTemplateManifest

from contentmemory.config import DEFAULT_TEMPLATE_PATH, Settings


class MemoryServiceError(RuntimeError):
    """Raised when Hindsight cannot be reached or returns an unrecoverable error."""


@dataclass(frozen=True)
class RetainOutcome:
    """Result of a retain operation, including background operation IDs if async."""

    document_id: str
    success: bool
    items_count: int
    is_async: bool
    operation_id: str | None = None
    operation_ids: list[str] = field(default_factory=list)
    learned_status: str = "retained"  # "retained" | "queued_background"


@dataclass(frozen=True)
class RecalledMemory:
    """A single recalled memory item with provenance and scores."""

    id: str
    text: str
    memory_type: str
    document_id: str | None
    context: str | None
    occurred_start: str | None
    mentioned_at: str | None
    tags: list[str]
    metadata: dict[str, str]
    score: float | None = None


@dataclass(frozen=True)
class ReflectOutcome:
    """Synthesized strategy answer from Hindsight reflect with evidence citations."""

    text: str
    memories_used: list[dict[str, Any]]
    mental_models_used: list[dict[str, Any]]
    directives_applied: list[dict[str, Any]]
    empty_bank: bool = False


@dataclass(frozen=True)
class MentalModelState:
    """Honest readiness state for a Hindsight mental model."""

    id: str
    name: str
    status: Literal["ready", "pending_initial_build", "stale_needs_refresh", "refresh_failed"]
    content: str | None
    source_query: str | None
    last_refreshed_at: str | None
    last_memory_seen_at: str | None
    last_refresh_failed_at: str | None
    is_stale: bool


@dataclass(frozen=True)
class OperationState:
    """Status of an asynchronous Hindsight background job."""

    operation_id: str
    status: str
    operation_type: str | None = None
    mental_model_id: str | None = None
    error_message: str | None = None
    completed_at: str | None = None


def _slugify(value: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in value.strip())
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return cleaned.strip("-") or "general"


def _normalize_timestamp(ts: datetime | str | None) -> str:
    if ts is None:
        return datetime.now(timezone.utc).isoformat()
    if isinstance(ts, datetime):
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts.isoformat()
    return ts.strip()


def _extract_recall_score(item: Any) -> float | None:
    scores = getattr(item, "scores", None)
    if scores is None:
        return None
    for attr in ("rrf_score", "rerank_score", "semantic_score", "score"):
        val = getattr(scores, attr, None)
        if val is not None:
            return float(val)
    return None


class ContentMemoryStore:
    """High-level Hindsight memory store for a single B2B SaaS brand."""

    def __init__(self, settings: Settings) -> None:
        if not settings.hindsight_api_url or not settings.hindsight_api_key:
            raise MemoryServiceError(
                "HINDSIGHT_API_URL and HINDSIGHT_API_KEY must be set in .env."
            )
        self.settings = settings
        self.bank_id = settings.bank_id

    def _make_client(self) -> Hindsight:
        return Hindsight(
            base_url=self.settings.hindsight_api_url,
            api_key=self.settings.hindsight_api_key,
            timeout=120.0,
        )

    @staticmethod
    def _run_coro(coro: Any) -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)
        # If an event loop is already running (e.g., certain Streamlit/Jupyter contexts),
        # run the coroutine on a dedicated worker thread with its own event loop.
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()

    def ensure_bank(self, template_path: Path | None = None, dry_run: bool = False) -> dict[str, Any]:
        """Create or update the brand memory bank from `bank-template.json`."""
        resolved = template_path or self.settings.template_path or DEFAULT_TEMPLATE_PATH
        raw = json.loads(resolved.read_text(encoding="utf-8"))
        manifest = BankTemplateManifest.from_dict(raw)
        if manifest is None:
            raise MemoryServiceError(f"Invalid bank template at {resolved}")

        async def _import() -> dict[str, Any]:
            client = self._make_client()
            try:
                api = BankTemplatesApi(client._api_client)
                resp = await api.import_bank_template(
                    bank_id=self.bank_id,
                    bank_template_manifest=manifest,
                    dry_run=dry_run,
                )
                if not dry_run and manifest.mental_models:
                    existing = await client.alist_mental_models(bank_id=self.bank_id, detail="metadata")
                    existing_by_id = {m.id: m for m in (existing.items or [])}
                    for mm in manifest.mental_models:
                        desired_tags = list(mm.tags or [])
                        current = existing_by_id.get(mm.id)
                        if current is not None and list(current.tags or []) != desired_tags:
                            await client.aupdate_mental_model(
                                bank_id=self.bank_id,
                                mental_model_id=mm.id,
                                tags=desired_tags,
                            )
                return {
                    "bank_id": resp.bank_id,
                    "config_applied": resp.config_applied,
                    "mental_models_created": resp.mental_models_created or [],
                    "mental_models_updated": resp.mental_models_updated or [],
                    "directives_created": resp.directives_created or [],
                    "directives_updated": resp.directives_updated or [],
                    "operation_ids": resp.operation_ids or [],
                    "dry_run": bool(resp.dry_run),
                }
            finally:
                await client.aclose()

        try:
            return self._run_coro(_import())
        except (ApiException, aiohttp.ClientError, TimeoutError, OSError) as exc:
            raise MemoryServiceError(f"Failed to provision Hindsight bank '{self.bank_id}': {exc}") from exc

    def retain_text(
        self,
        *,
        content: str,
        document_id: str,
        context: str,
        tags: list[str],
        timestamp: datetime | str | None = None,
        metadata: dict[str, str] | None = None,
        retain_async: bool = False,
    ) -> RetainOutcome:
        """Retain a single structured memory item with deterministic document_id."""
        ts_str = _normalize_timestamp(timestamp)

        async def _retain() -> RetainOutcome:
            client = self._make_client()
            try:
                resp = await client.aretain(
                    bank_id=self.bank_id,
                    content=content,
                    timestamp=ts_str,
                    context=context,
                    document_id=document_id,
                    metadata=metadata,
                    tags=tags,
                    retain_async=retain_async,
                )
                op_ids = list(resp.operation_ids or [])
                if resp.operation_id and resp.operation_id not in op_ids:
                    op_ids.insert(0, resp.operation_id)
                return RetainOutcome(
                    document_id=document_id,
                    success=bool(resp.success),
                    items_count=int(resp.items_count),
                    is_async=bool(resp.var_async),
                    operation_id=resp.operation_id,
                    operation_ids=op_ids,
                    learned_status="queued_background" if resp.var_async else "retained",
                )
            finally:
                await client.aclose()

        try:
            return self._run_coro(_retain())
        except (ApiException, aiohttp.ClientError, TimeoutError, OSError) as exc:
            raise MemoryServiceError(f"Failed to retain document '{document_id}': {exc}") from exc

    def retain_batch(
        self,
        items: list[dict[str, Any]],
        *,
        retain_async: bool = False,
    ) -> RetainOutcome:
        """Retain multiple structured memory items in a single Hindsight batch call."""
        if not items:
            return RetainOutcome(
                document_id="empty-batch",
                success=True,
                items_count=0,
                is_async=False,
                learned_status="retained",
            )

        async def _batch() -> RetainOutcome:
            client = self._make_client()
            try:
                resp = await client.aretain_batch(
                    bank_id=self.bank_id,
                    items=items,
                    retain_async=retain_async,
                )
                op_ids = list(resp.operation_ids or [])
                if resp.operation_id and resp.operation_id not in op_ids:
                    op_ids.insert(0, resp.operation_id)
                return RetainOutcome(
                    document_id=f"batch-{len(items)}",
                    success=bool(resp.success),
                    items_count=int(resp.items_count),
                    is_async=bool(resp.var_async),
                    operation_id=resp.operation_id,
                    operation_ids=op_ids,
                    learned_status="queued_background" if resp.var_async else "retained",
                )
            finally:
                await client.aclose()

        try:
            return self._run_coro(_batch())
        except (ApiException, aiohttp.ClientError, TimeoutError, OSError) as exc:
            raise MemoryServiceError(f"Failed to retain batch ({len(items)} items): {exc}") from exc

    def retain_brand_guideline(
        self,
        *,
        company: str,
        product_summary: str,
        audience: str,
        channels: list[str],
        voice_rules: list[str],
        banned_phrases: list[str],
        primary_goal: str,
        core_topics: list[str],
        document_id: str = "brand-guide-core",
        timestamp: str | None = None,
        synthetic: bool = False,
        retain_async: bool = False,
    ) -> RetainOutcome:
        """Retain brand voice, target audience, channels, and conversion goal."""
        content = (
            f"Brand Guideline for {company} ({'synthetic demo brand' if synthetic else 'brand profile'}):\n"
            f"- Product: {product_summary}\n"
            f"- Primary Audience: {audience}\n"
            f"- Active Channels: {', '.join(channels)}\n"
            f"- Primary Marketing Goal: {primary_goal}\n"
            f"- Core Content Topics: {', '.join(core_topics)}\n"
            f"- Brand Voice Rules: {'; '.join(voice_rules)}\n"
            f"- Banned Phrases / Anti-Patterns: {'; '.join(banned_phrases)}"
        )
        tags = ["kind:brand-voice", *[f"channel:{_slugify(c)}" for c in channels]]
        if synthetic:
            tags.append("data:synthetic")
        return self.retain_text(
            content=content,
            document_id=document_id,
            context="brand-voice-guideline",
            tags=tags,
            timestamp=timestamp,
            metadata={"company": company, "synthetic": str(synthetic).lower()},
            retain_async=retain_async,
        )

    def build_post_item(self, post: dict[str, Any]) -> dict[str, Any]:
        """Build a Hindsight retain item dict for a published post and its performance."""
        channel = str(post["channel"]).lower().strip()
        topic = str(post["topic"]).strip()
        fmt = str(post["format"]).strip()
        persona = str(post["persona"]).strip()
        pub_date = str(post["published_at"]).strip()
        post_id = str(post["post_id"]).strip()
        synthetic = bool(post.get("synthetic", False))

        metrics = post.get("metrics", {})
        impressions = metrics.get("impressions")
        clicks = metrics.get("clicks")
        open_rate = metrics.get("open_rate")
        engagement_rate = metrics.get("engagement_rate")
        conversions = metrics.get("conversions")
        tier = str(post.get("performance_tier", "median")).strip()
        subject_line = str(post.get("subject_line") or "").strip()

        metric_parts = []
        if impressions is not None:
            metric_parts.append(f"impressions={impressions}")
        if open_rate is not None:
            metric_parts.append(f"open_rate={open_rate}%")
        if clicks is not None:
            metric_parts.append(f"clicks={clicks}")
        if engagement_rate is not None:
            metric_parts.append(f"engagement_rate={engagement_rate}%")
        if conversions is not None:
            metric_parts.append(f"demo_signups={conversions}")

        label_tag = "[SYNTHETIC] " if synthetic else ""
        subject_line_block = (
            f"Email Subject Line: \"{subject_line}\" ({len(subject_line)} chars).\n"
            if subject_line
            else ""
        )
        content = (
            f"{label_tag}Published {channel} {fmt} on {pub_date} (post_id={post_id}): "
            f"\"{post['title']}\".\n"
            f"{subject_line_block}"
            f"Topic: {topic}. Target persona: {persona}. Author: {post.get('author', 'Marketing Team')}.\n"
            f"Summary: {post['summary']}\n"
            f"Hook/Angle: {post.get('hook', 'N/A')}\n"
            f"Performance ({tier}): {', '.join(metric_parts) if metric_parts else 'metrics pending'}."
        )
        if post.get("notes"):
            content += f"\nOutcome Notes: {post['notes']}"

        tags = [
            "kind:post",
            "kind:performance",
            f"channel:{_slugify(channel)}",
            f"format:{_slugify(fmt)}",
            f"topic:{_slugify(topic)}",
            f"persona:{_slugify(persona)}",
            f"tier:{_slugify(tier)}",
        ]
        if synthetic:
            tags.append("data:synthetic")

        return {
            "content": content,
            "timestamp": _normalize_timestamp(pub_date),
            "context": f"published-{channel}-post",
            "document_id": f"post-{_slugify(post_id)}",
            "tags": tags,
            "metadata": {
                "post_id": post_id,
                "channel": channel,
                "format": fmt,
                "topic": topic,
                "persona": persona,
                "published_at": pub_date,
                "synthetic": str(synthetic).lower(),
            },
        }

    def retain_published_post(self, post: dict[str, Any], *, retain_async: bool = False) -> RetainOutcome:
        """Retain a single published post + its performance numbers."""
        item = self.build_post_item(post)
        return self.retain_text(
            content=item["content"],
            document_id=item["document_id"],
            context=item["context"],
            tags=item["tags"],
            timestamp=item["timestamp"],
            metadata=item["metadata"],
            retain_async=retain_async,
        )

    def build_feedback_item(self, fb: dict[str, Any]) -> dict[str, Any]:
        """Build a Hindsight retain item dict for editor feedback on a draft."""
        decision = str(fb["decision"]).lower().strip()  # approved | edited | rejected
        channel = str(fb["channel"]).lower().strip()
        topic = str(fb["topic"]).strip()
        fb_date = str(fb["reviewed_at"]).strip()
        fb_id = str(fb["feedback_id"]).strip()
        synthetic = bool(fb.get("synthetic", False))
        label_tag = "[SYNTHETIC] " if synthetic else ""

        content = (
            f"{label_tag}Editor Feedback on {fb_date} ({fb_id}) — Decision: {decision.upper()}.\n"
            f"Channel: {channel}. Topic: {topic}. Reviewer: {fb.get('reviewer', 'Content Lead')}.\n"
            f"Draft excerpt/title: \"{fb['draft_title']}\"\n"
            f"Reason & Lesson: {fb['reason']}\n"
            f"Guidance for future drafts: {fb.get('actionable_rule', fb['reason'])}"
        )
        tags = [
            "kind:feedback",
            f"feedback:{_slugify(decision)}",
            f"channel:{_slugify(channel)}",
            f"topic:{_slugify(topic)}",
        ]
        if synthetic:
            tags.append("data:synthetic")

        return {
            "content": content,
            "timestamp": _normalize_timestamp(fb_date),
            "context": f"editor-feedback-{decision}",
            "document_id": f"feedback-{_slugify(fb_id)}",
            "tags": tags,
            "metadata": {
                "feedback_id": fb_id,
                "decision": decision,
                "channel": channel,
                "topic": topic,
                "reviewed_at": fb_date,
                "synthetic": str(synthetic).lower(),
            },
        }

    def retain_editor_feedback(self, fb: dict[str, Any], *, retain_async: bool = False) -> RetainOutcome:
        """Retain editor feedback (approved, edited, or rejected draft + reason)."""
        item = self.build_feedback_item(fb)
        return self.retain_text(
            content=item["content"],
            document_id=item["document_id"],
            context=item["context"],
            tags=item["tags"],
            timestamp=item["timestamp"],
            metadata=item["metadata"],
            retain_async=retain_async,
        )

    def retain_campaign_decision(
        self,
        *,
        decision_id: str,
        decided_at: str,
        title: str,
        rationale: str,
        channel: str = "all",
        topic: str = "strategy",
        synthetic: bool = False,
        retain_async: bool = False,
    ) -> RetainOutcome:
        """Retain a campaign or editorial strategy decision."""
        label_tag = "[SYNTHETIC] " if synthetic else ""
        content = (
            f"{label_tag}Campaign Decision on {decided_at} ({decision_id}): {title}.\n"
            f"Rationale: {rationale}"
        )
        tags = [
            "kind:decision",
            f"channel:{_slugify(channel)}",
            f"topic:{_slugify(topic)}",
        ]
        if synthetic:
            tags.append("data:synthetic")
        return self.retain_text(
            content=content,
            document_id=f"decision-{_slugify(decision_id)}",
            context="campaign-decision",
            tags=tags,
            timestamp=decided_at,
            metadata={"decision_id": decision_id, "synthetic": str(synthetic).lower()},
            retain_async=retain_async,
        )

    def retain_audience_comment(
        self,
        *,
        comment_id: str,
        commented_at: str,
        channel: str,
        persona: str,
        topic: str,
        comment_text: str,
        synthetic: bool = False,
        retain_async: bool = False,
    ) -> RetainOutcome:
        """Retain an audience comment or email reply from a buyer persona."""
        label_tag = "[SYNTHETIC] " if synthetic else ""
        content = (
            f"{label_tag}Audience Comment on {commented_at} ({channel}, persona={persona}, topic={topic}): "
            f"\"{comment_text}\""
        )
        tags = [
            "kind:comment",
            f"channel:{_slugify(channel)}",
            f"persona:{_slugify(persona)}",
            f"topic:{_slugify(topic)}",
        ]
        if synthetic:
            tags.append("data:synthetic")
        return self.retain_text(
            content=content,
            document_id=f"comment-{_slugify(comment_id)}",
            context="audience-comment",
            tags=tags,
            timestamp=commented_at,
            metadata={"comment_id": comment_id, "synthetic": str(synthetic).lower()},
            retain_async=retain_async,
        )

    def retain_prediction(
        self,
        *,
        prediction_id: str,
        created_at: str,
        channel: str,
        topic: str,
        format_name: str,
        persona: str,
        statement: str,
        metric_name: str,
        channel_median: float,
        target_value: float,
        evidence_summary: str,
        synthetic: bool = False,
        retain_async: bool = False,
    ) -> RetainOutcome:
        """Retain a falsifiable content performance prediction and its supporting evidence."""
        label_tag = "[SYNTHETIC] " if synthetic else ""
        content = (
            f"{label_tag}ContentMemory Prediction ({prediction_id}) recorded on {created_at}:\n"
            f"Channel: {channel} | Format: {format_name} | Topic: {topic} | Persona: {persona}.\n"
            f"Metric: {metric_name} | Channel Median Baseline: {channel_median} | Predicted Target: >= {target_value}.\n"
            f"Prediction Statement: {statement}\n"
            f"Evidence Cited: {evidence_summary}"
        )
        tags = [
            "kind:prediction",
            f"channel:{_slugify(channel)}",
            f"format:{_slugify(format_name)}",
            f"topic:{_slugify(topic)}",
            f"persona:{_slugify(persona)}",
        ]
        if synthetic:
            tags.append("data:synthetic")
        return self.retain_text(
            content=content,
            document_id=f"prediction-{_slugify(prediction_id)}",
            context="strategy-prediction",
            tags=tags,
            timestamp=created_at,
            metadata={
                "prediction_id": prediction_id,
                "channel": channel,
                "metric_name": metric_name,
                "synthetic": str(synthetic).lower(),
            },
            retain_async=retain_async,
        )

    def retain_lesson(
        self,
        *,
        prediction_id: str,
        evaluated_at: str,
        channel: str,
        topic: str,
        outcome: Literal["hit", "miss"],
        metric_name: str,
        channel_median: float,
        target_value: float,
        actual_value: float,
        lesson_text: str,
        linked_post_id: str | None = None,
        synthetic: bool = False,
        retain_async: bool = False,
    ) -> RetainOutcome:
        """Retain the honest hit/miss outcome and lesson learned after real results are logged."""
        label_tag = "[SYNTHETIC] " if synthetic else ""
        content = (
            f"{label_tag}Prediction Outcome & Lesson ({prediction_id}) evaluated on {evaluated_at}: "
            f"RESULT = {outcome.upper()}.\n"
            f"Channel: {channel} | Topic: {topic} | Linked Post: {linked_post_id or 'unlinked'}.\n"
            f"Metric ({metric_name}): Actual = {actual_value} vs. Target >= {target_value} "
            f"(Channel Median = {channel_median}).\n"
            f"Lesson Learned: {lesson_text}"
        )
        tags = [
            "kind:lesson",
            f"outcome:{outcome}",
            f"channel:{_slugify(channel)}",
            f"topic:{_slugify(topic)}",
        ]
        if synthetic:
            tags.append("data:synthetic")
        return self.retain_text(
            content=content,
            document_id=f"lesson-{_slugify(prediction_id)}",
            context=f"prediction-outcome-{outcome}",
            tags=tags,
            timestamp=evaluated_at,
            metadata={
                "prediction_id": prediction_id,
                "outcome": outcome,
                "channel": channel,
                "synthetic": str(synthetic).lower(),
            },
            retain_async=retain_async,
        )

    def recall(
        self,
        query: str,
        *,
        tags: list[str] | None = None,
        tags_match: Literal["any", "all", "any_strict", "all_strict", "exact"] = "any",
        budget: Literal["low", "mid", "high"] = "mid",
        max_tokens: int = 4096,
        types: list[str] | None = None,
    ) -> list[RecalledMemory]:
        """Retrieve relevant memories before making a recommendation or draft."""

        async def _recall() -> list[RecalledMemory]:
            client = self._make_client()
            try:
                resp = await client.arecall(
                    bank_id=self.bank_id,
                    query=query,
                    types=types,
                    max_tokens=max_tokens,
                    budget=budget,
                    tags=tags,
                    tags_match=tags_match,
                )
                items: list[RecalledMemory] = []
                for r in resp.results:
                    items.append(
                        RecalledMemory(
                            id=r.id,
                            text=r.text,
                            memory_type=r.type or "world",
                            document_id=r.document_id,
                            context=r.context,
                            occurred_start=r.occurred_start,
                            mentioned_at=r.mentioned_at,
                            tags=list(r.tags or []),
                            metadata=dict(r.metadata or {}),
                            score=_extract_recall_score(r),
                        )
                    )
                return items
            finally:
                await client.aclose()

        try:
            return self._run_coro(_recall())
        except ApiException as exc:
            if exc.status == 404:
                return []
            raise MemoryServiceError(f"Hindsight recall failed: {exc}") from exc
        except (aiohttp.ClientError, TimeoutError, OSError) as exc:
            raise MemoryServiceError(f"Hindsight unreachable during recall: {exc}") from exc

    def reflect(
        self,
        query: str,
        *,
        context: str | None = None,
        budget: Literal["low", "mid", "high"] = "mid",
        include_facts: bool = True,
        tags: list[str] | None = None,
        tags_match: Literal["any", "all", "any_strict", "all_strict", "exact"] = "any",
    ) -> ReflectOutcome:
        """Synthesize an evidence-grounded strategic answer over the memory bank."""

        async def _reflect() -> ReflectOutcome:
            client = self._make_client()
            try:
                resp = await client.areflect(
                    bank_id=self.bank_id,
                    query=query,
                    budget=budget,
                    context=context,
                    include_facts=include_facts,
                    tags=tags,
                    tags_match=tags_match,
                )
                based_on = resp.based_on
                memories_used = (
                    [m.to_dict() for m in (based_on.memories or [])] if based_on else []
                )
                mental_models_used = (
                    [mm.to_dict() for mm in (based_on.mental_models or [])] if based_on else []
                )
                directives_applied = (
                    [d.to_dict() for d in (based_on.directives or [])] if based_on else []
                )
                return ReflectOutcome(
                    text=resp.text,
                    memories_used=memories_used,
                    mental_models_used=mental_models_used,
                    directives_applied=directives_applied,
                    empty_bank=(not memories_used and not mental_models_used),
                )
            finally:
                await client.aclose()

        try:
            return self._run_coro(_reflect())
        except ApiException as exc:
            if exc.status == 404:
                return ReflectOutcome(
                    text="Memory bank does not exist yet or has no retained records.",
                    memories_used=[],
                    mental_models_used=[],
                    directives_applied=[],
                    empty_bank=True,
                )
            raise MemoryServiceError(f"Hindsight reflect failed: {exc}") from exc
        except (aiohttp.ClientError, TimeoutError, OSError) as exc:
            raise MemoryServiceError(f"Hindsight unreachable during reflect: {exc}") from exc

    def refresh_mental_models(
        self,
        model_ids: list[str] | None = None,
        mode: Literal["full"] | None = "full",
    ) -> dict[str, str]:
        """Trigger mental model refreshes and return {model_id: operation_id}."""

        async def _refresh() -> dict[str, str]:
            client = self._make_client()
            try:
                target_ids = model_ids
                if target_ids is None:
                    resp = await client.alist_mental_models(bank_id=self.bank_id, detail="basic")
                    target_ids = [m.id for m in (resp.items or [])]
                op_map: dict[str, str] = {}
                for mid in target_ids:
                    resp = await client.arefresh_mental_model(
                        bank_id=self.bank_id,
                        mental_model_id=mid,
                        mode=mode,
                    )
                    op_id = getattr(resp, "operation_id", None)
                    if op_id:
                        op_map[mid] = str(op_id)
                return op_map
            finally:
                await client.aclose()

        try:
            return self._run_coro(_refresh())
        except (ApiException, aiohttp.ClientError, TimeoutError, OSError) as exc:
            raise MemoryServiceError(f"Failed to refresh mental models: {exc}") from exc

    def get_operation_status(self, operation_id: str) -> OperationState:
        """Check status of a background retain or mental model refresh operation."""

        async def _get() -> OperationState:
            client = self._make_client()
            try:
                op = await client.operations.get_operation_status(
                    bank_id=self.bank_id,
                    operation_id=operation_id,
                )
                return OperationState(
                    operation_id=op.operation_id,
                    status=op.status,
                    operation_type=op.operation_type,
                    mental_model_id=op.mental_model_id,
                    error_message=op.error_message,
                    completed_at=op.completed_at,
                )
            finally:
                await client.aclose()

        try:
            return self._run_coro(_get())
        except (ApiException, aiohttp.ClientError, TimeoutError, OSError) as exc:
            raise MemoryServiceError(f"Failed to check operation '{operation_id}': {exc}") from exc

    def wait_for_operations(
        self,
        operation_ids: list[str],
        *,
        timeout_seconds: float = 60.0,
        poll_interval: float = 1.5,
    ) -> dict[str, OperationState]:
        """Poll background operations until terminal state or timeout."""
        pending = {op_id for op_id in operation_ids if op_id}
        results: dict[str, OperationState] = {}
        deadline = time.monotonic() + timeout_seconds

        while pending and time.monotonic() < deadline:
            for op_id in list(pending):
                state = self.get_operation_status(op_id)
                results[op_id] = state
                if state.status.lower() in {"completed", "failed", "cancelled"}:
                    pending.remove(op_id)
            if pending:
                time.sleep(poll_interval)

        for op_id in pending:
            if op_id not in results:
                results[op_id] = self.get_operation_status(op_id)
        return results

    def get_mental_model_states(self) -> list[MentalModelState]:
        """Return all mental models with honest readiness status."""

        async def _list() -> list[MentalModelState]:
            client = self._make_client()
            try:
                resp = await client.alist_mental_models(bank_id=self.bank_id, detail="content")
                states: list[MentalModelState] = []
                for m in resp.items or []:
                    if m.last_refresh_failed_at and not m.last_refreshed_at:
                        status: Literal[
                            "ready", "pending_initial_build", "stale_needs_refresh", "refresh_failed"
                        ] = "refresh_failed"
                    elif not m.last_refreshed_at or not (m.content or "").strip():
                        status = "pending_initial_build"
                    elif m.is_stale:
                        status = "stale_needs_refresh"
                    else:
                        status = "ready"

                    states.append(
                        MentalModelState(
                            id=m.id,
                            name=m.name,
                            status=status,
                            content=m.content,
                            source_query=m.source_query,
                            last_refreshed_at=m.last_refreshed_at,
                            last_memory_seen_at=m.last_memory_seen_at,
                            last_refresh_failed_at=m.last_refresh_failed_at,
                            is_stale=bool(m.is_stale),
                        )
                    )
                return states
            finally:
                await client.aclose()

        try:
            return self._run_coro(_list())
        except ApiException as exc:
            if exc.status == 404:
                return []
            raise MemoryServiceError(f"Failed to list mental models: {exc}") from exc
        except (aiohttp.ClientError, TimeoutError, OSError) as exc:
            raise MemoryServiceError(f"Hindsight unreachable while reading mental models: {exc}") from exc

    def list_documents_summary(self, limit: int = 100) -> dict[str, Any]:
        """Return document count and recent document metadata for bank inspection."""

        async def _docs() -> dict[str, Any]:
            client = self._make_client()
            try:
                resp = await client.alist_documents(bank_id=self.bank_id, limit=limit)
                return {
                    "total": getattr(resp, "total", len(resp.items)),
                    "items": [
                        {
                            "id": d.id,
                            "created_at": str(d.created_at) if d.created_at else None,
                            "updated_at": str(d.updated_at) if d.updated_at else None,
                            "tags": list(d.tags or []),
                        }
                        for d in resp.items
                    ],
                }
            finally:
                await client.aclose()

        try:
            return self._run_coro(_docs())
        except ApiException as exc:
            if exc.status == 404:
                return {"total": 0, "items": []}
            raise MemoryServiceError(f"Failed to list documents: {exc}") from exc
        except (aiohttp.ClientError, TimeoutError, OSError) as exc:
            raise MemoryServiceError(f"Hindsight unreachable while listing documents: {exc}") from exc

    def list_directives(self) -> list[dict[str, Any]]:
        """List active directives configured on the bank."""

        async def _dirs() -> list[dict[str, Any]]:
            client = self._make_client()
            try:
                resp = await client.alist_directives(bank_id=self.bank_id)
                return [
                    {
                        "id": d.id,
                        "name": d.name,
                        "content": d.content,
                        "priority": d.priority,
                        "is_active": d.is_active,
                    }
                    for d in (resp.items or [])
                ]
            finally:
                await client.aclose()

        try:
            return self._run_coro(_dirs())
        except ApiException as exc:
            if exc.status == 404:
                return []
            raise MemoryServiceError(f"Failed to list directives: {exc}") from exc
        except (aiohttp.ClientError, TimeoutError, OSError) as exc:
            raise MemoryServiceError(f"Hindsight unreachable while listing directives: {exc}") from exc
