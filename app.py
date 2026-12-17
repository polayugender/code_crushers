"""ContentMemory Streamlit App — Isolated Per-User B2B Content Strategy Agent."""

from __future__ import annotations

import json
import sys
import uuid
from dataclasses import replace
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
from contentmemory.workspaces import (
    WorkspacePaths,
    WorkspaceProfile,
    append_workspace_posts,
    ensure_workspace_initialized,
    get_workspace_paths,
    list_user_workspaces,
    load_workspace_posts,
    load_workspace_profile,
    save_workspace_profile,
    slugify_workspace,
)

st.set_page_config(
    page_title="ContentMemory — Personal Content Strategy Agent",
    page_icon="🧠",
    layout="wide",
)

BLANK_POSTS_CSV_TEMPLATE = (
    "post_id,channel,format,topic,persona,author,published_at,title,subject_line,hook,summary,"
    "impressions,open_rate,clicks,engagement_rate,conversions,notes\n"
    "post-001,linkedin,how-to,onboarding,Product Manager,Alex,2026-12-01,"
    "How we cut onboarding time in half,,Our 3-step checklist,Step-by-step walkthrough,"
    "4200,,185,4.4,7,High save rate\n"
)


def _init_session_state() -> None:
    defaults: dict[str, Any] = {
        "active_workspace": "",
        "demo_mode": False,
        "last_query": "What should we publish next week on LinkedIn, and why?",
        "off_response": None,
        "on_response": None,
        "recent_events": [],
        "pending_ops": {},
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val

    qp_ws = st.query_params.get("workspace")
    if qp_ws and not st.session_state.active_workspace and not st.session_state.demo_mode:
        st.session_state.active_workspace = slugify_workspace(str(qp_ws))


def _reset_workspace_session() -> None:
    st.session_state.off_response = None
    st.session_state.on_response = None
    st.session_state.recent_events = []
    st.session_state.pending_ops = {}


def _build_runtime(
    base_settings: Settings, ws_paths: WorkspacePaths
) -> tuple[Settings, ContentMemoryStore | None, ContentMemoryAgent | None, str | None]:
    ws_settings = replace(base_settings, bank_id=ws_paths.bank_id)
    try:
        store = ContentMemoryStore(ws_settings)
        agent = ContentMemoryAgent(ws_settings, store=store, posts_path=ws_paths.posts_path)
        return ws_settings, store, agent, None
    except (MemoryServiceError, AgentConfigurationError) as exc:
        return ws_settings, None, None, str(exc)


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


def _parse_csv_list(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _render_brand_profile_form(
    store: ContentMemoryStore, ws_paths: WorkspacePaths, profile: WorkspaceProfile, *, key_prefix: str
) -> None:
    st.subheader(f"Your Brand Profile (`{ws_paths.slug}`)")
    st.caption(
        "Enter your own company, voice, personas, and goals. ContentMemory retains this exclusively to your "
        f"private Hindsight bank (`{ws_paths.bank_id}`)."
    )
    with st.form(f"{key_prefix}_profile_form"):
        c1, c2 = st.columns(2)
        owner_name = c1.text_input("Your Name", value=profile.owner_name, placeholder="e.g., Alex Rivera")
        company_name = c2.text_input("Company / Brand Name", value=profile.company_name, placeholder="e.g., Acme Analytics")
        product_summary = st.text_area(
            "What does your product/company do?",
            value=profile.product_summary,
            placeholder="e.g., B2B SaaS tool helping RevOps teams automate CRM data hygiene.",
            height=80,
        )
        c3, c4 = st.columns(2)
        personas_str = c3.text_input(
            "Target Personas (comma-separated)",
            value=", ".join(profile.target_personas),
            placeholder="e.g., RevOps Lead, VP Sales",
        )
        topics_str = c4.text_input(
            "Core Content Topics (comma-separated)",
            value=", ".join(profile.core_topics),
            placeholder="e.g., pipeline attribution, CRM cleanup, forecasting",
        )
        channels = st.multiselect(
            "Active Channels",
            ["linkedin", "blog", "email"],
            default=[c for c in profile.channels if c in {"linkedin", "blog", "email"}] or ["linkedin", "blog", "email"],
        )
        primary_goal = st.text_input(
            "Primary Content Goal",
            value=profile.primary_goal,
            placeholder="e.g., More qualified product demo requests",
        )
        voice_rules_str = st.text_area(
            "Brand Voice Rules (one per line)",
            value="\n".join(profile.voice_rules),
            placeholder="Clear, practical, peer-to-peer\nLead with real workflows and numbers",
            height=80,
        )
        banned_str = st.text_input(
            "Banned Phrases / Words to Avoid (comma-separated)",
            value=", ".join(profile.banned_phrases),
            placeholder="e.g., game-changer, revolutionary, unlock synergies",
        )
        save_btn = st.form_submit_button("Save Brand Profile & Retain to Hindsight", type="primary")

    if save_btn:
        if not company_name.strip() or not product_summary.strip():
            st.error("Please provide at least your Company / Brand Name and Product Summary.")
            return

        updated = WorkspaceProfile(
            workspace_slug=ws_paths.slug,
            bank_id=ws_paths.bank_id,
            owner_name=owner_name.strip(),
            company_name=company_name.strip(),
            product_summary=product_summary.strip(),
            target_personas=_parse_csv_list(personas_str) or ["Target Buyer"],
            channels=channels or ["linkedin", "blog", "email"],
            voice_rules=[line.strip() for line in voice_rules_str.splitlines() if line.strip()] or ["Clear, helpful, practical"],
            banned_phrases=_parse_csv_list(banned_str),
            primary_goal=primary_goal.strip() or "Drive qualified conversions",
            core_topics=_parse_csv_list(topics_str) or ["product workflows"],
            created_at=profile.created_at or datetime.now(timezone.utc).isoformat(),
            is_demo=False,
        )
        try:
            with st.spinner("Provisioning your Hindsight bank and retaining brand profile..."):
                store.ensure_bank()
                outcome = store.retain_brand_guideline(
                    company=updated.company_name,
                    product_summary=updated.product_summary,
                    audience=", ".join(updated.target_personas),
                    channels=updated.channels,
                    voice_rules=updated.voice_rules,
                    banned_phrases=updated.banned_phrases or ["generic hype"],
                    primary_goal=updated.primary_goal,
                    core_topics=updated.core_topics,
                    document_id=f"brand-guide-{ws_paths.slug}",
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    synthetic=False,
                    retain_async=False,
                )
            save_workspace_profile(ws_paths, updated)
            _record_event("brand_profile", f"Saved brand guide for {updated.company_name}", outcome)
            st.success(
                f"Brand profile saved for **{updated.company_name}** and retained to Hindsight bank `{ws_paths.bank_id}`."
            )
            st.rerun()
        except MemoryServiceError as exc:
            st.error(f"Could not save brand profile to Hindsight: {exc}")


def _render_prediction_recorder(
    store: ContentMemoryStore,
    res: AgentResponse,
    ws_paths: WorkspacePaths,
    known_posts: list[dict[str, Any]],
    profile: WorkspaceProfile,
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
    p3.metric("Your Channel Median", ch_median if known_posts else "No posts yet")
    p4.metric("Target Threshold", f">= {target_num}")
    st.info(str(cand.get("statement") or ""))

    if st.button("Record Prediction to My Scorecard & Hindsight", key="record_pred_btn"):
        doc_ids = [m.document_id for m in res.recalled_memories if m.document_id][:6]
        ev_summary = "; ".join(doc_ids) if doc_ids else "Hindsight memory bank"
        default_persona = profile.target_personas[0] if profile.target_personas else "Target Buyer"
        default_topic = profile.core_topics[0] if profile.core_topics else "core topic"
        rec = create_prediction_record(
            channel=ch,
            format_name=str(cand.get("format", "how-to")),
            topic=str(cand.get("topic", default_topic)),
            persona=str(cand.get("persona", default_persona)),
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
            ledger = load_ledger(ws_paths.ledger_path)
            ledger.append(rec)
            save_ledger(ledger, ws_paths.ledger_path)
            _record_event("prediction", f"Recorded {rec.prediction_id} ({rec.channel} {rec.metric_name}>={rec.target_value})", outcome)
            st.success(f"Prediction `{rec.prediction_id}` recorded to your Scorecard and retained to Hindsight.")
        except MemoryServiceError as exc:
            st.error(f"Could not retain prediction: {exc}")


def _render_why_this_panel(res: AgentResponse) -> None:
    st.markdown("### Why this? (Your Hindsight Memory Evidence)")
    if res.warnings:
        for w in res.warnings:
            st.warning(w)

    if res.empty_bank:
        st.info(
            "Your workspace bank has 0 retained documents right now. Add your Brand Profile or log/upload your own "
            "past posts so ContentMemory learns your brand."
        )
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


def _render_inline_feedback_box(
    store: ContentMemoryStore, profile: WorkspaceProfile, res: AgentResponse
) -> None:
    with st.expander("Give Feedback on This Plan / Draft (Retained to Your Hindsight Bank)", expanded=False):
        with st.form("inline_feedback_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            decision = c1.selectbox("Decision", ["approved", "edited", "rejected"])
            channel = c2.selectbox("Channel", ["linkedin", "blog", "email"])
            topic = c3.text_input(
                "Topic",
                value=profile.core_topics[0] if profile.core_topics else "",
                placeholder="e.g., onboarding, pricing, retention",
            )
            reviewer = st.text_input("Reviewer", value=profile.owner_name, placeholder="Your name")
            draft_title = st.text_input("Draft / Plan Summary", value=st.session_state.last_query[:120])
            reason = st.text_area(
                "Reason (what worked, what to change, or why rejected)",
                placeholder="e.g., Tone was too formal; lead with a concrete customer question instead.",
            )
            actionable_rule = st.text_input(
                "Rule for future drafts (optional)",
                placeholder="e.g., Keep LinkedIn hooks under 2 lines with a concrete number.",
            )
            submitted = st.form_submit_button("Retain Feedback to My Memory")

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
                "topic": topic.strip() or "general",
                "reviewer": reviewer.strip() or "User",
                "reviewed_at": datetime.now(timezone.utc).isoformat(),
                "draft_title": draft_title.strip() or "Planner draft",
                "reason": reason.strip(),
                "actionable_rule": actionable_rule.strip() or reason.strip(),
            }
            try:
                outcome = store.retain_editor_feedback(fb_payload, retain_async=False)
                _record_event("feedback", f"{decision.upper()} ({channel}): {reason.strip()[:80]}", outcome)
                st.success(
                    f"Feedback retained (`{outcome.document_id}`, status=`{outcome.learned_status}`) to `{store.bank_id}`."
                )
            except MemoryServiceError as exc:
                st.error(f"Could not save feedback to Hindsight: {exc}")


def _render_planner_tab(
    store: ContentMemoryStore,
    agent: ContentMemoryAgent,
    ws_paths: WorkspacePaths,
    known_posts: list[dict[str, Any]],
    profile: WorkspaceProfile,
) -> None:
    brand_label = profile.company_name or ws_paths.slug
    st.subheader(f"Weekly Content Planner & Drafts — {brand_label}")
    st.caption(
        "Compare generic B2B advice (Memory OFF) against your workspace's Hindsight memory (Memory ON) "
        "on the exact same prompt."
    )

    sample_topic = profile.core_topics[0] if profile.core_topics else "our product's core use case"
    sample_persona = profile.target_personas[0] if profile.target_personas else "our target buyer"
    presets = [
        "What should we publish next week on LinkedIn, and why?",
        f"Plan next week's email newsletter and subject line for {brand_label}.",
        f"Draft a LinkedIn post for {sample_persona} about {sample_topic} in our brand voice.",
        f"Draft a practical blog post for {sample_persona} covering {sample_topic}.",
    ]
    preset_cols = st.columns(len(presets))
    for i, prompt_text in enumerate(presets):
        if preset_cols[i].button(prompt_text[:42] + ("..." if len(prompt_text) > 42 else ""), key=f"preset_{i}"):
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

            with st.spinner(f"Running Memory ON (recalling `{ws_paths.bank_id}`)..."):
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
                st.caption(f"Mode: `{off_res.mode}` | Model: `{off_res.model}` | Recalled: `0`")
                st.markdown(off_res.answer)

        with right_col:
            st.markdown("### Memory ON (Your Hindsight Bank)")
            if on_res is None:
                st.info("No Memory ON response yet.")
            else:
                st.caption(
                    f"Mode: `{on_res.mode}` | Model: `{on_res.model}` | "
                    f"Recalled: `{len(on_res.recalled_memories)}`"
                )
                st.markdown(on_res.answer)

        if on_res is not None:
            _render_prediction_recorder(store, on_res, ws_paths, known_posts, profile)
            st.divider()
            _render_why_this_panel(on_res)
            _render_inline_feedback_box(store, profile, on_res)


def _render_feedback_and_results_tab(
    store: ContentMemoryStore,
    ws_paths: WorkspacePaths,
    known_posts: list[dict[str, Any]],
    profile: WorkspaceProfile,
) -> None:
    if profile.is_demo:
        st.info("You are viewing the optional read-only FlowDesk Demo showcase. Create your own workspace in the sidebar to log your own data.")
        return

    left_col, right_col = st.columns(2)

    with left_col:
        st.subheader("Editor Feedback (Approve / Edit / Reject)")
        st.caption("Every editorial decision and reason is retained to your Hindsight bank so future drafts stay on-voice.")
        with st.form("standalone_feedback_form", clear_on_submit=True):
            decision = st.selectbox("Decision", ["approved", "edited", "rejected"], key="fb_dec")
            channel = st.selectbox("Channel", ["linkedin", "blog", "email"], key="fb_ch")
            topic = st.text_input(
                "Topic",
                value=profile.core_topics[0] if profile.core_topics else "",
                placeholder="e.g., onboarding, retention",
                key="fb_topic",
            )
            reviewer = st.text_input("Reviewer", value=profile.owner_name, placeholder="Your name", key="fb_rev")
            draft_title = st.text_input("Draft Title / Hook", key="fb_title", placeholder="e.g., 3 mistakes in our pricing page")
            reason = st.text_area("Why was it approved, edited, or rejected?", key="fb_reason")
            rule = st.text_input("Actionable rule for future drafts", key="fb_rule")
            if st.form_submit_button("Retain Editor Feedback", type="primary"):
                if not draft_title.strip() or not reason.strip():
                    st.error("Both draft title and reason are required.")
                else:
                    fb_id = f"fb-ui-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:5]}"
                    try:
                        store.ensure_bank()
                        outcome = store.retain_editor_feedback(
                            {
                                "feedback_id": fb_id,
                                "synthetic": False,
                                "decision": decision,
                                "channel": channel,
                                "topic": topic.strip() or "general",
                                "reviewer": reviewer.strip() or "User",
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
        st.subheader("Log Your Published Content & Performance")
        st.caption("Log a single post or upload your own CSV (bad rows and duplicates are isolated safely).")

        with st.form("log_single_post_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            post_id = c1.text_input(
                "Post ID",
                value=f"post-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M')}",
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
            persona = c5.text_input(
                "Target Persona",
                value=profile.target_personas[0] if profile.target_personas else "",
                placeholder="e.g., Founder, RevOps Lead",
            )
            topic = st.text_input(
                "Topic",
                value=profile.core_topics[0] if profile.core_topics else "",
                placeholder="e.g., customer onboarding",
                key="log_topic",
            )
            title = st.text_input("Title / Headline")
            subject_line = st.text_input("Email Subject Line (optional, for email channel)")
            summary = st.text_area("Post Summary / Key Takeaway")

            m1, m2, m3, m4, m5 = st.columns(5)
            impressions = m1.number_input("Impressions", min_value=0, value=0, step=100)
            open_rate = m2.number_input("Open % (email)", min_value=0.0, max_value=100.0, value=0.0, step=0.5)
            clicks = m3.number_input("Clicks", min_value=0, value=0, step=10)
            eng_rate = m4.number_input("Eng %", min_value=0.0, max_value=100.0, value=0.0, step=0.1)
            conversions = m5.number_input("Conversions", min_value=0, value=0, step=1)
            notes = st.text_input("Outcome Notes (optional)")

            ledger = load_ledger(ws_paths.ledger_path)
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
                    tier = "top-performer" if conversions >= 8 or eng_rate >= 4.0 else ("underperformer" if conversions <= 1 and eng_rate < 1.5 else "median")
                    post_payload = {
                        "post_id": post_id.strip(),
                        "synthetic": False,
                        "channel": channel,
                        "format": fmt,
                        "topic": topic.strip() or "general",
                        "persona": persona.strip() or "General Buyer",
                        "author": profile.owner_name or "Team",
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
                            "conversions": int(conversions),
                        },
                        "performance_tier": tier,
                        "notes": notes.strip(),
                    }
                    try:
                        store.ensure_bank()
                        outcome = store.retain_published_post(post_payload, retain_async=False)
                        append_workspace_posts(ws_paths, [post_payload])
                        _record_event("post_results", f"{post_id.strip()} ({channel}, conv={conversions}, eng={eng_rate}%)", outcome)
                        st.success(f"Retained `{outcome.document_id}` ({outcome.learned_status}) and updated your workspace baselines.")

                        if not selected_pred_label.startswith("(None"):
                            target_pid = selected_pred_label.split(" | ", 1)[0]
                            for rec in ledger:
                                if rec.prediction_id == target_pid:
                                    metric_lookup = {
                                        "impressions": float(impressions),
                                        "open_rate": float(open_rate),
                                        "clicks": float(clicks),
                                        "engagement_rate": float(eng_rate),
                                        "conversions": float(conversions),
                                    }
                                    actual_val = metric_lookup.get(rec.metric_name, float(eng_rate))
                                    evaluate_prediction(
                                        rec,
                                        actual_value=actual_val,
                                        linked_post_id=post_id.strip(),
                                        notes=notes.strip(),
                                    )
                                    save_ledger(ledger, ws_paths.ledger_path)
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
                                        st.success(f"Prediction `{rec.prediction_id}` marked **HIT**! Hit rate: {sc['hit_rate_pct']}%")
                                    else:
                                        st.warning(f"Prediction `{rec.prediction_id}` marked **MISS**. Hit rate: {sc['hit_rate_pct']}%")
                                    break
                    except MemoryServiceError as exc:
                        st.error(f"Could not retain post results: {exc}")

        st.markdown("#### Bulk Upload Your Posts / Metrics CSV")
        st.download_button(
            "Download Blank CSV Template",
            data=BLANK_POSTS_CSV_TEMPLATE,
            file_name="contentmemory_posts_template.csv",
            mime="text/csv",
        )
        csv_kind = st.radio("CSV type", ["Posts + Metrics CSV", "Metrics Update CSV"], horizontal=True)
        uploaded = st.file_uploader("Upload your CSV file", type=["csv"])
        if uploaded is not None:
            raw_csv = uploaded.getvalue().decode("utf-8", errors="replace")
            existing_ids = {str(p.get("post_id")) for p in known_posts if p.get("post_id")}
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

            if parsed.valid_rows and st.button("Retain Valid CSV Rows to My Hindsight Bank"):
                try:
                    store.ensure_bank()
                    if csv_kind.startswith("Posts"):
                        items = [store.build_post_item(row) for row in parsed.valid_rows]
                        res = store.retain_batch(items, retain_async=False)
                        append_workspace_posts(ws_paths, parsed.valid_rows)
                        _record_event("csv_upload", f"Retained {res.items_count} posts from CSV", res)
                        st.success(f"Retained {res.items_count} valid rows (`{res.learned_status}`) into `{store.bank_id}`.")
                    else:
                        count = 0
                        for row in parsed.valid_rows:
                            m = row["metrics"]
                            text = (
                                f"Performance update for post_id={row['post_id']}: "
                                f"impressions={m['impressions']}, open_rate={m['open_rate']}, "
                                f"clicks={m['clicks']}, engagement_rate={m['engagement_rate']}%, "
                                f"conversions={m['conversions']}. Notes: {row['notes']}"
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
                        st.success(f"Retained {count} metric update(s) into `{store.bank_id}`.")
                except MemoryServiceError as exc:
                    st.error(f"CSV retain failed: {exc}")


def _render_scorecard_tab(
    store: ContentMemoryStore,
    ws_paths: WorkspacePaths,
    known_posts: list[dict[str, Any]],
) -> None:
    st.subheader("Self-Scoring Scorecard — Honest Hit Rate Over Time")
    st.caption(
        "Medians and prediction hit/miss rates below are computed exclusively from this workspace's own logged posts and evaluations."
    )

    medians = compute_channel_medians(known_posts)
    if medians:
        st.markdown("#### Your Channel Medians (Computed From Your Posts)")
        m_cols = st.columns(3)
        li_val = medians.get("linkedin", {}).get("engagement_rate")
        em_val = medians.get("email", {}).get("open_rate")
        bl_val = medians.get("blog", {}).get("conversions")
        m_cols[0].metric("LinkedIn Median Engagement", f"{li_val}%" if li_val is not None else "no posts yet")
        m_cols[1].metric("Email Median Open Rate", f"{em_val}%" if em_val is not None else "no emails yet")
        m_cols[2].metric("Blog Median Conversions", f"{bl_val}" if bl_val is not None else "no blog posts yet")
    else:
        st.info("No posts logged in this workspace yet. Log or upload your past posts to compute your channel medians.")

    ledger = load_ledger(ws_paths.ledger_path)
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
            actual_val = c1.number_input("Actual Observed Metric Value", min_value=0.0, value=0.0, step=0.1)
            linked_post = c2.text_input("Linked Post ID (optional)")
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
                            save_ledger(ledger, ws_paths.ledger_path)
                            _record_event("prediction_eval", f"{rec.prediction_id}: {rec.status.upper()}", out)
                            st.rerun()
                        except MemoryServiceError as exc:
                            st.error(f"Could not retain lesson to Hindsight: {exc}")
                        break

    st.markdown("#### Your Prediction & Lesson Ledger")
    if not ledger:
        st.info("No predictions recorded in this workspace yet.")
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


def _render_learned_tab(store: ContentMemoryStore) -> None:
    st.subheader(f"What I've Learned (`{store.bank_id}`)")
    st.caption(
        "Mental models synthesize asynchronously from your workspace's Hindsight memories. "
        "Status badges reflect true server readiness."
    )

    c1, c2 = st.columns([1, 1])
    if c1.button("Refresh Mental Models", type="primary"):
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
                        st.warning(f"`{label}` (`{op_id[:8]}...`): **{op_state.status}** (still running)")
                except MemoryServiceError as exc:
                    st.error(f"Could not check `{op_id}`: {exc}")

    try:
        states = store.get_mental_model_states()
    except MemoryServiceError as exc:
        st.error(f"Hindsight unreachable while loading mental models: {exc}")
        return

    if not states:
        st.info("No mental models built for this workspace yet. Retain your brand profile or posts first.")
    else:
        for mm in states:
            badge = {
                "ready": "READY",
                "stale_needs_refresh": "STALE — REFRESH RECOMMENDED",
                "pending_initial_build": "PENDING INITIAL BUILD",
                "refresh_failed": "REFRESH FAILED",
            }[mm.status]
            title = f"{mm.name} (`{mm.id}`) — [{badge}]"
            with st.expander(title, expanded=(mm.id in {"what-performs", "brand-voice"} and bool(mm.content))):
                st.caption(
                    f"Last refreshed: `{mm.last_refreshed_at or 'never'}` | Stale flag: `{mm.is_stale}`"
                )
                if mm.content:
                    st.markdown(mm.content)
                else:
                    st.info("No synthesized content yet (retain brand profile/posts and refresh mental models).")

    st.divider()
    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("#### Recent Session Changes")
        if not st.session_state.recent_events:
            st.caption("No new feedback or metrics logged in this session yet.")
        else:
            for ev in st.session_state.recent_events[:10]:
                st.write(f"- **{ev['time']}** [{ev['kind']}] ({ev['learned_status']}): {ev['detail']}")

    with col_b:
        st.markdown("#### Documents in Your Hindsight Bank")
        try:
            docs = store.list_documents_summary(limit=12)
            st.caption(f"Total documents in `{store.bank_id}`: **{docs['total']}**")
            for d in docs["items"][:10]:
                st.write(f"- `{d['id']}` — updated `{str(d.get('updated_at') or '')[:19]}`")
        except MemoryServiceError as exc:
            st.error(f"Could not load document list: {exc}")


def _render_health_tab(settings: Settings, store: ContentMemoryStore) -> None:
    st.subheader("Workspace Bank & Active Directives")
    st.write(f"- **Hindsight URL:** `{settings.hindsight_api_url}`")
    st.write(f"- **Your Bank ID:** `{settings.bank_id}`")
    st.write(f"- **Groq Model:** `{settings.groq_model}`")

    if st.button("Provision / Re-sync Bank Template"):
        try:
            info = store.ensure_bank()
            st.success(f"Bank template synced: {info}")
        except MemoryServiceError as exc:
            st.error(f"Bank sync failed: {exc}")

    try:
        directives = store.list_directives()
        st.markdown("#### Active Hindsight Directives")
        if not directives:
            st.info("Provision your bank first to activate the 4 strategist directives.")
        for d in directives:
            st.write(f"- **{d['name']}** (priority={d['priority']}, active={d['is_active']}): {d['content']}")
    except MemoryServiceError as exc:
        st.error(f"Could not load directives: {exc}")


def _render_workspace_sidebar(base_settings: Settings) -> WorkspacePaths | None:
    with st.sidebar:
        st.header("Your Workspace")
        st.caption("Each user gets an isolated Hindsight memory bank and personal dataset.")

        existing = list_user_workspaces()
        if existing:
            selected_existing = st.selectbox(
                "Switch existing user workspace",
                ["(select workspace)"] + existing,
                index=(existing.index(st.session_state.active_workspace) + 1)
                if st.session_state.active_workspace in existing
                else 0,
            )
            if (
                selected_existing != "(select workspace)"
                and selected_existing != st.session_state.active_workspace
            ):
                st.session_state.active_workspace = selected_existing
                st.session_state.demo_mode = False
                st.query_params["workspace"] = selected_existing
                _reset_workspace_session()
                st.rerun()

        with st.form("create_or_open_ws_form"):
            raw_slug = st.text_input(
                "Create or open workspace ID",
                placeholder="e.g., yugender-brand or acme-saas",
            )
            if st.form_submit_button("Start / Open My Workspace", type="primary"):
                if not raw_slug.strip():
                    st.error("Enter a workspace or brand name.")
                else:
                    slug = slugify_workspace(raw_slug)
                    paths = ensure_workspace_initialized(slug)
                    try:
                        ws_store = ContentMemoryStore(replace(base_settings, bank_id=paths.bank_id))
                        ws_store.ensure_bank()
                    except MemoryServiceError as exc:
                        st.warning(f"Workspace created locally; Hindsight sync pending: {exc}")
                    st.session_state.active_workspace = slug
                    st.session_state.demo_mode = False
                    st.query_params["workspace"] = slug
                    _reset_workspace_session()
                    st.rerun()

        st.divider()
        demo_toggle = st.checkbox(
            "Preview sample FlowDesk showcase",
            value=st.session_state.demo_mode,
            help="Optional read-only showcase with 6 months of synthetic FlowDesk data. Leave off to use only your own data.",
        )
        if demo_toggle != st.session_state.demo_mode:
            st.session_state.demo_mode = demo_toggle
            _reset_workspace_session()
            st.rerun()

        if st.session_state.demo_mode:
            return get_workspace_paths("flowdesk-demo", is_demo=True)
        if st.session_state.active_workspace:
            return ensure_workspace_initialized(st.session_state.active_workspace)
        return None


def main() -> None:
    _init_session_state()
    base_settings = load_settings()

    st.title("ContentMemory — Personal Content Strategy Agent")
    st.caption("Isolated per-user Hindsight memory bank · Groq (`openai/gpt-oss-120b`)")

    ws_paths = _render_workspace_sidebar(base_settings)
    if ws_paths is None:
        st.info(
            "Welcome! Enter your own **Workspace / Brand ID** in the left sidebar (or below) to start with a "
            "**clean, private Hindsight memory bank** containing only your own data."
        )
        with st.form("landing_ws_form"):
            new_ws = st.text_input(
                "Enter your name or brand workspace ID",
                placeholder="e.g., alex-marketing or nova-cloud",
            )
            if st.form_submit_button("Create My Private Workspace", type="primary"):
                if not new_ws.strip():
                    st.error("Please enter a workspace or brand name.")
                else:
                    slug = slugify_workspace(new_ws)
                    paths = ensure_workspace_initialized(slug)
                    try:
                        ws_store = ContentMemoryStore(replace(base_settings, bank_id=paths.bank_id))
                        ws_store.ensure_bank()
                    except MemoryServiceError as exc:
                        st.warning(f"Workspace initialized locally; Hindsight sync warning: {exc}")
                    st.session_state.active_workspace = slug
                    st.session_state.demo_mode = False
                    st.query_params["workspace"] = slug
                    _reset_workspace_session()
                    st.rerun()
        return

    ws_settings, store, agent, init_err = _build_runtime(base_settings, ws_paths)
    if init_err or store is None or agent is None:
        st.error(f"Startup configuration error: {init_err}")
        st.info("Verify `.env` contains `HINDSIGHT_API_URL`, `HINDSIGHT_API_KEY`, `GROQ_API_KEY`, and `GROQ_MODEL=openai/gpt-oss-120b`.")
        return

    profile = load_workspace_profile(ws_paths)
    known_posts = load_workspace_posts(ws_paths)

    with st.sidebar:
        st.divider()
        st.write(f"**Active Workspace:** `{ws_paths.slug}`")
        st.write(f"**Hindsight Bank:** `{ws_paths.bank_id}`")
        st.write(f"**Brand:** {profile.company_name or '(not set yet)'}")
        st.write(f"**Your Logged Posts:** `{len(known_posts)}`")
        try:
            docs_meta = store.list_documents_summary(limit=5)
            st.metric("Hindsight Documents", docs_meta["total"])
        except MemoryServiceError:
            st.error("Hindsight Unreachable")
        if st.session_state.pending_ops:
            st.warning(f"Pending background jobs: {len(st.session_state.pending_ops)}")

    if profile.is_demo:
        st.warning("Viewing the optional FlowDesk sample showcase (`flowdesk-content-memory`). Uncheck 'Preview sample FlowDesk showcase' in the sidebar to return to your private workspace.")

    tab_planner, tab_setup, tab_feedback, tab_scorecard, tab_learned, tab_health = st.tabs(
        [
            "Planner & Drafts (OFF vs ON)",
            "Brand Setup (Your Info)",
            "Feedback & Log Results",
            "Self-Scorecard (Hit / Miss)",
            "What I've Learned",
            "Bank Health & Directives",
        ]
    )

    with tab_planner:
        _render_planner_tab(store, agent, ws_paths, known_posts, profile)
    with tab_setup:
        if profile.is_demo:
            st.info("Switch to your own workspace in the sidebar to edit your personal brand profile.")
        else:
            _render_brand_profile_form(store, ws_paths, profile, key_prefix="tab_setup")
    with tab_feedback:
        _render_feedback_and_results_tab(store, ws_paths, known_posts, profile)
    with tab_scorecard:
        _render_scorecard_tab(store, ws_paths, known_posts)
    with tab_learned:
        _render_learned_tab(store)
    with tab_health:
        _render_health_tab(ws_settings, store)


if __name__ == "__main__":
    main()
