"""ContentMemory Streamlit App — B2B SaaS Content Strategy Agent powered by Hindsight."""

from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import streamlit as st

REPO_ROOT = Path(__file__).resolve().parent
SRC_DIR = REPO_ROOT / "src"
for _p in (str(REPO_ROOT), str(SRC_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from contentmemory.agent import AgentConfigurationError, AgentResponse, ContentMemoryAgent
from contentmemory.config import Settings, load_settings
from contentmemory.ingestion import parse_metrics_csv, parse_posts_csv
from contentmemory.memory import ContentMemoryStore, MemoryServiceError, RetainOutcome
from contentmemory.predictions import (
    compute_channel_medians,
    compute_scorecard,
    create_prediction_record,
    evaluate_prediction,
    load_ledger,
    save_ledger,
)


st.set_page_config(
    page_title="ContentMemory — FlowDesk Strategy Agent",
    page_icon="🧠",
    layout="wide",
)


def _init_session_state() -> None:
    defaults: dict[str, Any] = {
        "last_query": "What should we publish next week on LinkedIn, and why?",
        "off_response": None,
        "on_response": None,
        "recent_events": [],
        "pending_ops": {},
        "ingested_post_ids": set(),
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _load_runtime() -> tuple[Settings, ContentMemoryStore | None, ContentMemoryAgent | None, str | None]:
    settings = load_settings()
    try:
        store = ContentMemoryStore(settings)
        agent = ContentMemoryAgent(settings, store=store)
        return settings, store, agent, None
    except (MemoryServiceError, AgentConfigurationError) as exc:
        return settings, None, None, str(exc)


def _load_known_posts() -> list[dict[str, Any]]:
    posts_path = REPO_ROOT / "data" / "flowdesk_posts.json"
    if not posts_path.exists():
        return []
    try:
        return json.loads(posts_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


def _record_event(kind: str, detail: str, outcome: RetainOutcome | None = None) -> None:
    entry = {
        "time": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
        "kind": kind,
        "detail": detail,
        "learned_status": outcome.learned_status if outcome else "info",
        "operation_ids": outcome.operation_ids if outcome else [],
    }
    st.session_state.recent_events.insert(0, entry)
    if outcome and outcome.operation_ids:
        for op_id in outcome.operation_ids:
            st.session_state.pending_ops[op_id] = kind


def _render_prediction_recorder(
    store: ContentMemoryStore,
    res: AgentResponse,
    known_posts: list[dict[str, Any]],
) -> None:
    cand = res.prediction_candidate
    if not cand or res.empty_bank or res.memory_unavailable:
        return

    medians = compute_channel_medians(known_posts)
    ch = str(cand.get("channel", "linkedin")).lower()
    metric_name = str(cand.get("metric_name", "engagement_rate"))
    ch_median = medians.get(ch, {}).get(metric_name, 0.0)
    target_val = cand.get("target_value")
    try:
        target_num = float(target_val) if target_val is not None else round(max(ch_median * 1.1, ch_median + 0.3), 2)
    except (TypeError, ValueError):
        target_num = round(max(ch_median * 1.1, ch_median + 0.3), 2)

    st.markdown("### Self-Scoring Prediction")
    p1, p2, p3, p4 = st.columns(4)
    p1.metric("Channel", ch.title())
    p2.metric("Predicted Metric", metric_name)
    p3.metric("Channel Median", ch_median)
    p4.metric("Target Threshold", f">= {target_num}")
    st.info(str(cand.get("statement") or ""))

    if st.button("Record Prediction to Scorecard & Hindsight", key="record_pred_btn"):
        doc_ids = [m.document_id for m in res.recalled_memories if m.document_id][:6]
        ev_summary = "; ".join(doc_ids) if doc_ids else "Hindsight mental models"
        rec = create_prediction_record(
            channel=ch,
            format_name=str(cand.get("format", "how-to")),
            topic=str(cand.get("topic", "customer retention")),
            persona=str(cand.get("persona", "Arjun")),
            title_or_angle=str(cand.get("title_or_angle", st.session_state.last_query[:80])),
            medians=medians,
            metric_name=metric_name,
            target_value=target_num,
            statement=str(cand.get("statement") or ""),
            evidence_doc_ids=doc_ids,
            evidence_summary=ev_summary,
            synthetic=False,
        )
        try:
            outcome = store.retain_prediction(
                prediction_id=rec.prediction_id,
                created_at=rec.created_at,
                channel=rec.channel,
                topic=rec.topic,
                format_name=rec.format,
                persona=rec.persona,
                statement=rec.statement,
                metric_name=rec.metric_name,
                channel_median=rec.channel_median,
                target_value=rec.target_value,
                evidence_summary=rec.evidence_summary,
                synthetic=False,
                retain_async=False,
            )
            ledger = load_ledger()
            ledger.append(rec)
            save_ledger(ledger)
            _record_event("prediction", f"Recorded {rec.prediction_id} ({rec.channel} {rec.metric_name}>={rec.target_value})", outcome)
            st.success(f"Prediction `{rec.prediction_id}` recorded to Scorecard and retained to Hindsight.")
        except MemoryServiceError as exc:
            st.error(f"Could not retain prediction: {exc}")


def _render_scorecard_tab(store: ContentMemoryStore, known_posts: list[dict[str, Any]]) -> None:
    st.subheader("Self-Scoring Scorecard — Honest Hit Rate Over Time")
    st.caption(
        "Every recommendation predicts one metric against FlowDesk's real channel median. "
        "When results arrive, ContentMemory scores itself honestly (including misses) and retains the lesson."
    )

    medians = compute_channel_medians(known_posts)
    if medians:
        st.markdown("#### Current Channel Medians (Computed from History)")
        m_cols = st.columns(3)
        m_cols[0].metric("LinkedIn Median Engagement", f"{medians.get('linkedin', {}).get('engagement_rate', 0)}%")
        m_cols[1].metric("Email Median Open Rate", f"{medians.get('email', {}).get('open_rate', 0)}%")
        m_cols[2].metric("Blog Median Demo Sign-ups", f"{medians.get('blog', {}).get('conversions', 0)}")

    ledger = load_ledger()
    scorecard = compute_scorecard(ledger)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Evaluated Predictions", scorecard["evaluated"])
    k2.metric("Hits", scorecard["hits"])
    k3.metric("Misses", scorecard["misses"])
    k4.metric("Hit Rate", f"{scorecard['hit_rate_pct']}%" if scorecard["hit_rate_pct"] is not None else "n/a")

    if scorecard["timeline"]:
        import pandas as pd

        df = pd.DataFrame(scorecard["timeline"])
        st.markdown("#### Cumulative Hit Rate Over Time (%)")
        st.line_chart(df.set_index("step")["cumulative_hit_rate_pct"])

    pending = [r for r in ledger if r.status == "pending"]
    if pending:
        st.markdown("#### Evaluate a Pending Prediction")
        with st.form("quick_eval_form", clear_on_submit=True):
            chosen_label = st.selectbox(
                "Pending prediction",
                [f"{r.prediction_id} | {r.channel} {r.metric_name}>={r.target_value} | {r.topic}" for r in pending],
            )
            c1, c2 = st.columns(2)
            actual_val = c1.number_input("Actual Observed Metric Value", min_value=0.0, value=4.5, step=0.1)
            linked_post = c2.text_input("Linked Post ID (optional)", value="fd-live-eval")
            eval_notes = st.text_input("Notes / Why did it hit or miss?")
            if st.form_submit_button("Score & Retain Lesson", type="primary"):
                pid = chosen_label.split(" | ", 1)[0]
                for rec in ledger:
                    if rec.prediction_id == pid:
                        evaluate_prediction(
                            rec,
                            actual_value=float(actual_val),
                            linked_post_id=linked_post.strip() or None,
                            notes=eval_notes.strip(),
                        )
                        try:
                            out = store.retain_lesson(
                                prediction_id=rec.prediction_id,
                                evaluated_at=rec.evaluated_at or datetime.now(timezone.utc).isoformat(),
                                channel=rec.channel,
                                topic=rec.topic,
                                outcome=rec.status,  # type: ignore[arg-type]
                                metric_name=rec.metric_name,
                                channel_median=rec.channel_median,
                                target_value=rec.target_value,
                                actual_value=float(actual_val),
                                lesson_text=rec.lesson or "",
                                linked_post_id=linked_post.strip() or None,
                                synthetic=False,
                                retain_async=False,
                            )
                            save_ledger(ledger)
                            _record_event("prediction_eval", f"{rec.prediction_id}: {rec.status.upper()}", out)
                            st.rerun()
                        except MemoryServiceError as exc:
                            st.error(f"Could not retain lesson to Hindsight: {exc}")
                        break

    st.markdown("#### Prediction & Lesson Ledger")
    if not ledger:
        st.info("No predictions recorded yet. Run a plan in 'Planner & Drafts' and click 'Record Prediction to Scorecard'.")
    else:
        for rec in reversed(ledger):
            status_tag = {"hit": "HIT", "miss": "MISS", "pending": "PENDING"}[rec.status]
            header = (
                f"[{status_tag}] {rec.prediction_id} · {rec.channel.upper()} ({rec.format}) · "
                f"{rec.topic} · target {rec.metric_name} >= {rec.target_value} (median {rec.channel_median})"
            )
            with st.expander(header, expanded=(rec.status != "pending")):
                st.write(f"**Statement:** {rec.statement}")
                st.write(f"**Evidence:** {rec.evidence_summary or ', '.join(rec.evidence_doc_ids) or 'n/a'}")
                if rec.actual_value is not None:
                    st.write(f"**Actual Result:** `{rec.actual_value}` (Post: `{rec.linked_post_id or 'n/a'}`)")
                if rec.lesson:
                    if rec.status == "hit":
                        st.success(rec.lesson)
                    else:
                        st.warning(rec.lesson)


def _render_why_this_panel(res: AgentResponse) -> None:
    st.markdown("### Why this? (Hindsight Memory Evidence)")
    if res.warnings:
        for w in res.warnings:
            st.warning(w)

    if res.empty_bank:
        st.info("No historical memories were found because the bank is currently empty.")
        return
    if res.memory_unavailable:
        st.error("Hindsight memory could not be reached for this request. No metrics were invented.")
        return

    meta_col1, meta_col2, meta_col3 = st.columns(3)
    meta_col1.metric("Recalled Memories", len(res.recalled_memories))
    meta_col2.metric("Mental Models Used", len(res.mental_models_used))
    meta_col3.metric("Execution Mode", res.mode)

    if res.mental_models_used or res.directives_applied:
        st.caption(
            f"**Mental models:** {', '.join(res.mental_models_used) or 'none'}  |  "
            f"**Directives:** {', '.join(res.directives_applied) or 'bank defaults active'}"
        )

    if not res.recalled_memories:
        st.info("No individual memories were returned for this turn.")
    else:
        for idx, mem in enumerate(res.recalled_memories[:10], start=1):
            date_label = mem.occurred_start[:10] if mem.occurred_start else "n/a"
            doc_label = mem.document_id or "consolidated-observation"
            header = f"{idx}. [{mem.memory_type}] {doc_label} ({date_label})"
            with st.expander(header, expanded=(idx <= 3)):
                st.write(mem.text)
                if mem.tags:
                    st.caption(f"Tags: `{'`, `'.join(mem.tags)}`")

    if res.tool_calls_log:
        with st.expander("Agent Tool Trace & Fallbacks", expanded=False):
            st.json(res.tool_calls_log)


def _render_inline_feedback_box(store: ContentMemoryStore, res: AgentResponse) -> None:
    with st.expander("Give Feedback on This Plan / Draft (Retained to Hindsight)", expanded=False):
        with st.form("inline_feedback_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            decision = c1.selectbox("Decision", ["approved", "edited", "rejected"])
            channel = c2.selectbox("Channel", ["linkedin", "blog", "email"])
            topic = c3.selectbox(
                "Topic",
                ["customer retention", "ticket response time", "support automation", "strategy"],
            )
            reviewer = st.text_input("Reviewer", value="Samir Rao (Head of Marketing)")
            draft_title = st.text_input(
                "Draft / Plan Summary",
                value=st.session_state.last_query[:120],
            )
            reason = st.text_area(
                "Reason (what worked, what to change, or why rejected)",
                placeholder="e.g., Great 3-step structure and concrete numbers, or: Too vague in line 1 — name the refund delay cost.",
            )
            actionable_rule = st.text_input(
                "Rule for future drafts (optional)",
                placeholder="e.g., Keep LinkedIn hooks anchored to a concrete support queue stat.",
            )
            submitted = st.form_submit_button("Retain Feedback to Memory")

        if submitted:
            if not reason.strip():
                st.error("Please enter a reason so ContentMemory learns *why*.")
                return
            fb_id = f"fb-ui-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:5]}"
            fb_payload = {
                "feedback_id": fb_id,
                "synthetic": False,
                "decision": decision,
                "channel": channel,
                "topic": topic,
                "reviewer": reviewer.strip() or "Content Lead",
                "reviewed_at": datetime.now(timezone.utc).isoformat(),
                "draft_title": draft_title.strip() or "Planner draft",
                "reason": reason.strip(),
                "actionable_rule": actionable_rule.strip() or reason.strip(),
            }
            try:
                outcome = store.retain_editor_feedback(fb_payload, retain_async=False)
                _record_event("feedback", f"{decision.upper()} ({channel} / {topic}): {reason.strip()[:80]}", outcome)
                st.success(
                    f"Feedback retained (`{outcome.document_id}`, status=`{outcome.learned_status}`). "
                    "Refresh mental models in 'What I've Learned' to consolidate into Brand Voice."
                )
            except MemoryServiceError as exc:
                st.error(f"Could not save feedback to Hindsight: {exc}")


def _render_planner_tab(store: ContentMemoryStore, agent: ContentMemoryAgent) -> None:
    st.subheader("Weekly Content Planner & Drafts — Memory OFF vs Memory ON")
    st.caption(
        "Compare generic B2B advice (Memory OFF) against FlowDesk's memory-grounded strategist (Memory ON) "
        "on the exact same prompt."
    )

    presets = [
        "What should we publish next week on LinkedIn, and why?",
        "Plan next week's email newsletter and subject line for FlowDesk.",
        "Draft a LinkedIn post for Arjun on customer retention using our brand voice.",
        "Draft a practical blog comparison for Priya on shared Gmail vs. a lightweight helpdesk.",
    ]
    preset_cols = st.columns(len(presets))
    for i, prompt_text in enumerate(presets):
        if preset_cols[i].button(prompt_text[:44] + ("..." if len(prompt_text) > 44 else ""), key=f"preset_{i}"):
            st.session_state.last_query = prompt_text

    query = st.text_area(
        "Ask ContentMemory for next week's plan or a draft:",
        value=st.session_state.last_query,
        height=85,
    )
    col_btn1, col_btn2 = st.columns([2, 3])
    compare_mode = col_btn1.radio(
        "Run mode",
        ["Side-by-side (Memory OFF + ON)", "Memory ON only"],
        horizontal=True,
    )
    run_clicked = col_btn2.button("Run ContentMemory", type="primary", use_container_width=True)

    if run_clicked:
        if not query.strip():
            st.warning("Enter a planning or drafting request first.")
        else:
            st.session_state.last_query = query.strip()
            if compare_mode.startswith("Side-by-side"):
                with st.spinner("Running Memory OFF (generic baseline)..."):
                    try:
                        st.session_state.off_response = agent.run(query.strip(), memory_enabled=False)
                    except Exception as exc:
                        st.error(f"Memory OFF call failed: {exc}")
                        st.session_state.off_response = None
            else:
                st.session_state.off_response = None

            with st.spinner("Running Memory ON (recalling FlowDesk history & reflecting)..."):
                try:
                    st.session_state.on_response = agent.run(query.strip(), memory_enabled=True)
                except Exception as exc:
                    st.error(f"Memory ON call failed: {exc}")
                    st.session_state.on_response = None

    off_res: AgentResponse | None = st.session_state.off_response
    on_res: AgentResponse | None = st.session_state.on_response

    if off_res is not None or on_res is not None:
        left_col, right_col = st.columns(2)
        with left_col:
            st.markdown("### Memory OFF (Generic LLM)")
            if off_res is None:
                st.info("Run in 'Side-by-side' mode to see the generic Memory OFF response here.")
            else:
                st.caption(f"Mode: `{off_res.mode}` | Model: `{off_res.model}` | Recalled memories: `0`")
                st.markdown(off_res.answer)

        with right_col:
            st.markdown("### Memory ON (ContentMemory + Hindsight)")
            if on_res is None:
                st.info("No Memory ON response yet.")
            else:
                st.caption(
                    f"Mode: `{on_res.mode}` | Model: `{on_res.model}` | "
                    f"Recalled: `{len(on_res.recalled_memories)}`"
                )
                st.markdown(on_res.answer)

        if on_res is not None:
            _render_prediction_recorder(store, on_res, _load_known_posts())
            st.divider()
            _render_why_this_panel(on_res)
            _render_inline_feedback_box(store, on_res)


def _render_feedback_and_results_tab(store: ContentMemoryStore, known_posts: list[dict[str, Any]]) -> None:
    left_col, right_col = st.columns(2)

    with left_col:
        st.subheader("Editor Feedback (Approve / Edit / Reject)")
        st.caption("Every editorial decision and reason is retained to Hindsight so future drafts stay on-voice.")
        with st.form("standalone_feedback_form", clear_on_submit=True):
            decision = st.selectbox("Decision", ["approved", "edited", "rejected"], key="fb_dec")
            channel = st.selectbox("Channel", ["linkedin", "blog", "email"], key="fb_ch")
            topic = st.selectbox(
                "Topic",
                ["customer retention", "ticket response time", "support automation", "strategy"],
                key="fb_topic",
            )
            reviewer = st.text_input("Reviewer", value="Samir Rao", key="fb_rev")
            draft_title = st.text_input("Draft Title / Hook", key="fb_title")
            reason = st.text_area("Why was it approved, edited, or rejected?", key="fb_reason")
            rule = st.text_input("Actionable rule for future drafts", key="fb_rule")
            if st.form_submit_button("Retain Editor Feedback", type="primary"):
                if not draft_title.strip() or not reason.strip():
                    st.error("Both draft title and reason are required.")
                else:
                    fb_id = f"fb-ui-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:5]}"
                    try:
                        outcome = store.retain_editor_feedback(
                            {
                                "feedback_id": fb_id,
                                "synthetic": False,
                                "decision": decision,
                                "channel": channel,
                                "topic": topic,
                                "reviewer": reviewer.strip() or "Editor",
                                "reviewed_at": datetime.now(timezone.utc).isoformat(),
                                "draft_title": draft_title.strip(),
                                "reason": reason.strip(),
                                "actionable_rule": rule.strip() or reason.strip(),
                            },
                            retain_async=False,
                        )
                        _record_event("feedback", f"{decision.upper()}: {draft_title.strip()}", outcome)
                        st.success(f"Retained `{outcome.document_id}` ({outcome.learned_status}).")
                    except MemoryServiceError as exc:
                        st.error(f"Hindsight error: {exc}")

    with right_col:
        st.subheader("Log Published Content & Performance")
        st.caption("Log a single post's results or upload a CSV (bad rows and duplicates are isolated safely).")

        with st.form("log_single_post_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            post_id = c1.text_input(
                "Post ID",
                value=f"fd-live-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M')}",
            )
            pub_date = c2.text_input(
                "Publish Date (ISO)",
                value=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            )
            c3, c4, c5 = st.columns(3)
            channel = c3.selectbox("Channel", ["linkedin", "blog", "email"], key="log_ch")
            fmt = c4.selectbox(
                "Format",
                ["how-to", "teardown", "case-study", "comparison", "announcement", "opinion", "newsletter"],
            )
            persona = c5.selectbox("Persona", ["Priya", "Arjun"])
            topic = st.selectbox(
                "Topic",
                ["customer retention", "ticket response time", "support automation"],
                key="log_topic",
            )
            title = st.text_input("Title / Headline")
            subject_line = st.text_input("Email Subject Line (optional, for email channel)")
            summary = st.text_area("Post Summary / Key Takeaway")

            m1, m2, m3, m4, m5 = st.columns(5)
            impressions = m1.number_input("Impressions", min_value=0, value=3500, step=100)
            open_rate = m2.number_input("Open % (email)", min_value=0.0, max_value=100.0, value=0.0, step=0.5)
            clicks = m3.number_input("Clicks", min_value=0, value=140, step=10)
            eng_rate = m4.number_input("Eng %", min_value=0.0, max_value=100.0, value=4.2, step=0.1)
            demos = m5.number_input("Demo Sign-ups", min_value=0, value=6, step=1)
            notes = st.text_input("Outcome Notes (optional)")

            ledger = load_ledger()
            pending_preds = [r for r in ledger if r.status == "pending"]
            pred_options = ["(None — log post only)"] + [
                f"{r.prediction_id} | {r.channel} {r.metric_name}>={r.target_value} | {r.topic}"
                for r in pending_preds
            ]
            selected_pred_label = st.selectbox("Evaluate Pending Prediction (optional)", pred_options)

            if st.form_submit_button("Log & Retain Results", type="primary"):
                if not post_id.strip() or not title.strip() or not summary.strip():
                    st.error("Post ID, Title, and Summary are required.")
                else:
                    tier = "top-performer" if demos >= 9 or eng_rate >= 4.4 else ("underperformer" if demos <= 2 and eng_rate < 2.0 else "median")
                    post_payload = {
                        "post_id": post_id.strip(),
                        "synthetic": False,
                        "channel": channel,
                        "format": fmt,
                        "topic": topic,
                        "persona": persona,
                        "author": "Maya Patel",
                        "published_at": pub_date.strip(),
                        "title": title.strip(),
                        "subject_line": subject_line.strip(),
                        "hook": "",
                        "summary": summary.strip(),
                        "metrics": {
                            "impressions": int(impressions),
                            "open_rate": float(open_rate) if channel == "email" and open_rate > 0 else None,
                            "clicks": int(clicks),
                            "engagement_rate": float(eng_rate),
                            "conversions": int(demos),
                        },
                        "performance_tier": tier,
                        "notes": notes.strip(),
                    }
                    try:
                        outcome = store.retain_published_post(post_payload, retain_async=False)
                        st.session_state.ingested_post_ids.add(post_id.strip())
                        _record_event("post_results", f"{post_id.strip()} ({channel}, demos={demos}, eng={eng_rate}%)", outcome)
                        st.success(f"Retained `{outcome.document_id}` ({outcome.learned_status}).")

                        if not selected_pred_label.startswith("(None"):
                            target_pid = selected_pred_label.split(" | ", 1)[0]
                            for rec in ledger:
                                if rec.prediction_id == target_pid:
                                    metric_lookup = {
                                        "impressions": float(impressions),
                                        "open_rate": float(open_rate),
                                        "clicks": float(clicks),
                                        "engagement_rate": float(eng_rate),
                                        "conversions": float(demos),
                                    }
                                    actual_val = metric_lookup.get(rec.metric_name, float(eng_rate))
                                    evaluate_prediction(
                                        rec,
                                        actual_value=actual_val,
                                        linked_post_id=post_id.strip(),
                                        notes=notes.strip(),
                                    )
                                    save_ledger(ledger)
                                    lesson_out = store.retain_lesson(
                                        prediction_id=rec.prediction_id,
                                        evaluated_at=rec.evaluated_at or datetime.now(timezone.utc).isoformat(),
                                        channel=rec.channel,
                                        topic=rec.topic,
                                        outcome=rec.status,  # type: ignore[arg-type]
                                        metric_name=rec.metric_name,
                                        channel_median=rec.channel_median,
                                        target_value=rec.target_value,
                                        actual_value=actual_val,
                                        lesson_text=rec.lesson or "",
                                        linked_post_id=post_id.strip(),
                                        synthetic=False,
                                        retain_async=False,
                                    )
                                    _record_event("prediction_eval", f"{rec.prediction_id}: {rec.status.upper()}", lesson_out)
                                    sc = compute_scorecard(ledger)
                                    if rec.status == "hit":
                                        st.success(f"Prediction `{rec.prediction_id}` marked **HIT**! Overall hit rate: {sc['hit_rate_pct']}%")
                                    else:
                                        st.warning(f"Prediction `{rec.prediction_id}` marked **MISS** (reported honestly). Overall hit rate: {sc['hit_rate_pct']}%")
                                    break
                    except MemoryServiceError as exc:
                        st.error(f"Could not retain post results: {exc}")

        st.markdown("#### Bulk CSV Upload (Posts or Metrics)")
        csv_kind = st.radio("CSV type", ["Posts + Metrics CSV", "Metrics Update CSV"], horizontal=True)
        uploaded = st.file_uploader("Upload CSV file", type=["csv"])
        if uploaded is not None:
            raw_csv = uploaded.getvalue().decode("utf-8", errors="replace")
            existing_ids = {p["post_id"] for p in known_posts} | set(st.session_state.ingested_post_ids)
            if csv_kind.startswith("Posts"):
                parsed = parse_posts_csv(raw_csv, existing_post_ids=existing_ids)
            else:
                parsed = parse_metrics_csv(raw_csv)

            st.write(
                f"Parsed CSV -> **Valid:** {len(parsed.valid_rows)} | "
                f"**Skipped duplicates:** {len(parsed.duplicates)} | "
                f"**Row errors:** {len(parsed.errors)}"
            )
            if parsed.errors:
                with st.expander(f"View {len(parsed.errors)} CSV Row Error(s)", expanded=True):
                    for err in parsed.errors:
                        st.error(f"Row {err.row_number}: {err.reason}")
            if parsed.duplicates:
                with st.expander(f"View {len(parsed.duplicates)} Duplicate Row(s)", expanded=False):
                    for dup in parsed.duplicates:
                        st.warning(f"Row {dup['row_number']} ({dup['post_id']}): {dup['reason']}")

            if parsed.valid_rows and st.button("Retain Valid CSV Rows to Hindsight"):
                try:
                    if csv_kind.startswith("Posts"):
                        items = [store.build_post_item(row) for row in parsed.valid_rows]
                        res = store.retain_batch(items, retain_async=False)
                        for row in parsed.valid_rows:
                            st.session_state.ingested_post_ids.add(row["post_id"])
                        _record_event("csv_upload", f"Retained {res.items_count} posts from CSV", res)
                        st.success(f"Retained {res.items_count} valid rows (`{res.learned_status}`).")
                    else:
                        count = 0
                        for row in parsed.valid_rows:
                            m = row["metrics"]
                            text = (
                                f"Performance update for post_id={row['post_id']}: "
                                f"impressions={m['impressions']}, open_rate={m['open_rate']}, "
                                f"clicks={m['clicks']}, engagement_rate={m['engagement_rate']}%, "
                                f"demo_signups={m['conversions']}. Notes: {row['notes']}"
                            )
                            store.retain_text(
                                content=text,
                                document_id=f"perf-{row['post_id']}",
                                context="metrics-csv-update",
                                tags=["kind:performance", "source:csv-upload"],
                                timestamp=row.get("published_at"),
                                retain_async=False,
                            )
                            count += 1
                        _record_event("metrics_csv", f"Retained {count} metric updates from CSV")
                        st.success(f"Retained {count} metric update(s).")
                except MemoryServiceError as exc:
                    st.error(f"CSV retain failed: {exc}")


def _render_learned_tab(store: ContentMemoryStore) -> None:
    st.subheader("What I've Learned (Mental Models & Recent Memory)")
    st.caption(
        "Mental models update asynchronously in Hindsight after new memories consolidate. "
        "Status badges reflect true server readiness—nothing is marked learned until Hindsight finishes."
    )

    c1, c2 = st.columns([1, 1])
    if c1.button("Refresh All Mental Models", type="primary"):
        try:
            op_map = store.refresh_mental_models(mode="full")
            for mm_id, op_id in op_map.items():
                st.session_state.pending_ops[op_id] = f"refresh:{mm_id}"
            st.info(f"Queued {len(op_map)} background refresh operation(s). Click 'Check Background Jobs' to poll status.")
        except MemoryServiceError as exc:
            st.error(f"Failed to queue refresh: {exc}")

    if c2.button("Check Background Jobs"):
        if not st.session_state.pending_ops:
            st.info("No pending background operations tracked in this session.")
        else:
            for op_id, label in list(st.session_state.pending_ops.items()):
                try:
                    op_state = store.get_operation_status(op_id)
                    if op_state.status.lower() == "completed":
                        st.success(f"`{label}` (`{op_id[:8]}...`): **completed**")
                        st.session_state.pending_ops.pop(op_id, None)
                    elif op_state.status.lower() in {"failed", "cancelled"}:
                        st.error(f"`{label}` (`{op_id[:8]}...`): **{op_state.status}** — {op_state.error_message}")
                        st.session_state.pending_ops.pop(op_id, None)
                    else:
                        st.warning(f"`{label}` (`{op_id[:8]}...`): **{op_state.status}** (still running in background)")
                except MemoryServiceError as exc:
                    st.error(f"Could not check `{op_id}`: {exc}")

    try:
        states = store.get_mental_model_states()
    except MemoryServiceError as exc:
        st.error(f"Hindsight unreachable while loading mental models: {exc}")
        return

    if not states:
        st.info("No mental models found on this bank yet.")
    else:
        for mm in states:
            badge = {
                "ready": "READY",
                "stale_needs_refresh": "STALE — REFRESH RECOMMENDED",
                "pending_initial_build": "PENDING INITIAL BUILD",
                "refresh_failed": "REFRESH FAILED",
            }[mm.status]
            title = f"{mm.name} (`{mm.id}`) — [{badge}]"
            with st.expander(title, expanded=(mm.id in {"what-performs", "brand-voice"})):
                st.caption(
                    f"Last refreshed: `{mm.last_refreshed_at or 'never'}` | "
                    f"Stale flag: `{mm.is_stale}`"
                )
                if mm.content:
                    st.markdown(mm.content)
                else:
                    st.info("Mental model has not finished building content yet.")

    st.divider()
    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("#### Recent Session Changes")
        if not st.session_state.recent_events:
            st.caption("No new feedback or metrics logged in this browser session yet.")
        else:
            for ev in st.session_state.recent_events[:10]:
                st.write(f"- **{ev['time']}** [{ev['kind']}] ({ev['learned_status']}): {ev['detail']}")

    with col_b:
        st.markdown("#### Recent Documents in Hindsight Bank")
        try:
            docs = store.list_documents_summary(limit=12)
            st.caption(f"Total documents in `{store.bank_id}`: **{docs['total']}**")
            for d in docs["items"][:10]:
                st.write(f"- `{d['id']}` — updated `{str(d.get('updated_at') or '')[:19]}`")
        except MemoryServiceError as exc:
            st.error(f"Could not load document list: {exc}")


def _render_learning_curve_tab(settings: Settings) -> None:
    st.subheader("Learning Curve Demo: Interaction 1 → Interaction 5 → Interaction 20")
    st.caption(
        "Same request across three real Hindsight memory banks: "
        "`\"Plan next week's LinkedIn posts to get more demo sign-ups.\"`"
    )

    story_path = REPO_ROOT / "docs" / "demo_script_60s.md"
    if story_path.exists():
        with st.expander("60-Second Demo Story & Pitch Script", expanded=False):
            st.markdown(story_path.read_text(encoding="utf-8"))

    snapshot_path = REPO_ROOT / "data" / "learning_curve_run.json"
    c1, c2 = st.columns([2, 3])
    run_live = c1.button("Run Live Across All 3 Stages (~45s)", type="primary")
    c2.caption(
        "Runs live against `flowdesk-demo-stage1` (0 memories), `flowdesk-demo-stage5` "
        "(brand guide + 4 editor feedbacks), and `flowdesk-content-memory` (6-month history)."
    )

    if run_live:
        with st.spinner("Running live Interaction 1, 5, and 20 against Hindsight + Groq..."):
            try:
                from scripts.demo import run_learning_curve  # type: ignore

                payload = run_learning_curve()
                st.success(f"Live learning curve run completed at {payload['generated_at']}")
            except Exception as exc:
                st.error(f"Live learning curve run failed: {exc}")

    if not snapshot_path.exists():
        st.info("No saved live run yet. Run `python scripts/demo.py` or click 'Run Live Across All 3 Stages' above.")
        return

    try:
        payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        st.error(f"Could not read learning curve snapshot: {exc}")
        return

    st.caption(
        f"Captured live at `{payload.get('generated_at', 'n/a')}` | "
        f"Model: `{payload.get('model', settings.groq_model)}` | "
        f"Query: `{payload.get('query', '')}`"
    )

    stages = payload.get("stages", [])
    if stages:
        cols = st.columns(len(stages))
        for col, stage in zip(cols, stages):
            with col:
                st.markdown(f"### {stage['stage']}")
                st.caption(
                    f"Bank: `{stage['bank_id']}` | Mode: `{stage['mode']}` | "
                    f"Recalled: `{stage['recalled_count']}`"
                )
                if stage.get("recalled_preview"):
                    with st.expander(f"Recalled Evidence ({stage['recalled_count']})", expanded=False):
                        for mem in stage["recalled_preview"]:
                            st.write(f"- **[{mem['type']} | {mem['document_id']}]** {mem['text']}")
                st.markdown(stage["answer"])


def _render_health_tab(settings: Settings, store: ContentMemoryStore) -> None:
    st.subheader("Bank Configuration & Directives")
    st.write(f"- **Hindsight URL:** `{settings.hindsight_api_url}`")
    st.write(f"- **Bank ID:** `{settings.bank_id}`")
    st.write(f"- **Groq Model:** `{settings.groq_model}`")

    if st.button("Re-sync Bank Template (`agent/content-strategist/bank-template.json`)"):
        try:
            info = store.ensure_bank()
            st.success(f"Bank template synced: {info}")
        except MemoryServiceError as exc:
            st.error(f"Bank sync failed: {exc}")

    try:
        directives = store.list_directives()
        st.markdown("#### Active Hindsight Directives")
        for d in directives:
            st.write(f"- **{d['name']}** (priority={d['priority']}, active={d['is_active']}): {d['content']}")
    except MemoryServiceError as exc:
        st.error(f"Could not load directives: {exc}")


def main() -> None:
    _init_session_state()
    settings, store, agent, init_err = _load_runtime()

    st.title("ContentMemory — B2B Content Strategy Agent")
    st.caption(
        "FlowDesk Marketing Workspace · Powered by Hindsight Memory & Groq (`openai/gpt-oss-120b`)"
    )

    if init_err or store is None or agent is None:
        st.error(f"Startup configuration error: {init_err}")
        st.info("Verify `.env` contains `HINDSIGHT_API_URL`, `HINDSIGHT_API_KEY`, `GROQ_API_KEY`, and `GROQ_MODEL=openai/gpt-oss-120b`.")
        return

    with st.sidebar:
        st.header("Workspace Status")
        st.write(f"**Company:** FlowDesk")
        st.write(f"**Bank:** `{settings.bank_id}`")
        st.write(f"**LLM:** `{settings.groq_model}`")
        try:
            docs_meta = store.list_documents_summary(limit=5)
            st.metric("Retained Documents", docs_meta["total"])
        except MemoryServiceError:
            st.error("Hindsight Unreachable")
        if st.session_state.pending_ops:
            st.warning(f"Pending background jobs: {len(st.session_state.pending_ops)}")

    known_posts = _load_known_posts()

    tab_planner, tab_feedback, tab_scorecard, tab_demo, tab_learned, tab_health = st.tabs(
        [
            "Planner & Drafts (OFF vs ON)",
            "Feedback & Log Results",
            "Self-Scorecard (Hit / Miss)",
            "Learning Curve (1 → 5 → 20)",
            "What I've Learned",
            "Bank Health & Directives",
        ]
    )

    with tab_planner:
        _render_planner_tab(store, agent)
    with tab_feedback:
        _render_feedback_and_results_tab(store, known_posts)
    with tab_scorecard:
        _render_scorecard_tab(store, known_posts)
    with tab_demo:
        _render_learning_curve_tab(settings)
    with tab_learned:
        _render_learned_tab(store)
    with tab_health:
        _render_health_tab(settings, store)


if __name__ == "__main__":
    main()
