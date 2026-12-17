"""ContentMemory Streamlit App — Authenticated, Owner-Isolated B2B Content Strategy Agent."""

from __future__ import annotations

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
        sys.path.insert(0, str(_p))

from contentmemory.agent import AgentConfigurationError, AgentResponse, ContentMemoryAgent
from contentmemory.backup import create_sqlite_backup, verify_backup_restore
from contentmemory.config import Settings, load_settings
from contentmemory.db import (
    AuthorizationError,
    ContentMemoryDB,
    RateLimitExceededError,
    UserAccount,
    WorkspaceRecord,
)
from contentmemory.ingestion import parse_metrics_csv, parse_posts_csv
from contentmemory.memory import ContentMemoryStore, MemoryServiceError, RetainOutcome
from contentmemory.predictions import (
    compute_channel_medians,
    compute_scorecard,
    create_prediction_record,
    evaluate_prediction,
)
from contentmemory.security import (
    SecurityValidationError,
    validate_channel,
    validate_csv_upload,
    validate_post_id,
    validate_publish_date,
    validate_text_field,
)
from contentmemory.workspaces import WorkspaceProfile, get_workspace_paths, load_workspace_posts, load_workspace_profile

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


def _get_db() -> ContentMemoryDB:
    return ContentMemoryDB()


def _init_session_state() -> None:
    defaults: dict[str, Any] = {
        "auth_user_id": "",
        "active_workspace_slug": "",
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


def _reset_workspace_session() -> None:
    st.session_state.off_response = None
    st.session_state.on_response = None
    st.session_state.recent_events = []
    st.session_state.pending_ops = {}


def _require_admin(user: UserAccount) -> None:
    if user.role != "admin":
        raise AuthorizationError("Admin privileges are required for this action.")


def _require_workspace_owner(db: ContentMemoryDB, slug: str, user: UserAccount) -> WorkspaceRecord:
    return db.get_owned_workspace(slug=slug, owner_user_id=user.user_id)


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
    return [part.strip() for part in raw.split(",") if part.strip()][:20]


def _render_auth_gate(db: ContentMemoryDB) -> UserAccount | None:
    user_id = st.session_state.auth_user_id
    if user_id:
        user = db.get_user_by_id(user_id)
        if user is not None:
            return user
        st.session_state.auth_user_id = ""

    st.info(
        "Sign in or create an account to access your private ContentMemory workspaces and Hindsight memory banks."
    )
    tab_login, tab_register = st.tabs(["Sign In", "Create Account"])

    with tab_login:
        with st.form("login_form"):
            username = st.text_input("Username", placeholder="e.g., alex.rivera")
            password = st.text_input("Password", type="password")
            if st.form_submit_button("Sign In", type="primary"):
                try:
                    user = db.authenticate_user(username=username, password=password)
                    st.session_state.auth_user_id = user.user_id
                    st.session_state.active_workspace_slug = ""
                    st.session_state.demo_mode = False
                    _reset_workspace_session()
                    st.rerun()
                except (SecurityValidationError, AuthorizationError, RateLimitExceededError) as exc:
                    st.error(str(exc))

    with tab_register:
        with st.form("register_form"):
            new_user = st.text_input("Username (3-32 lowercase chars)", placeholder="e.g., alex.rivera")
            display_name = st.text_input("Your Name", placeholder="e.g., Alex Rivera")
            pw1 = st.text_input("Password (min 8 chars)", type="password")
            pw2 = st.text_input("Confirm Password", type="password")
            if st.form_submit_button("Create Account", type="primary"):
                if pw1 != pw2:
                    st.error("Passwords do not match.")
                else:
                    try:
                        user = db.register_user(
                            username=new_user,
                            password=pw1,
                            display_name=display_name,
                        )
                        st.session_state.auth_user_id = user.user_id
                        st.session_state.active_workspace_slug = ""
                        st.session_state.demo_mode = False
                        _reset_workspace_session()
                        st.success(f"Account created ({user.username}, role={user.role}).")
                        st.rerun()
                    except (SecurityValidationError, RateLimitExceededError) as exc:
                        st.error(str(exc))
    return None


def _render_brand_profile_form(
    db: ContentMemoryDB,
    user: UserAccount,
    ws: WorkspaceRecord,
    store: ContentMemoryStore,
) -> None:
    profile = ws.profile
    st.subheader(f"Your Brand Profile (`{ws.slug}`)")
    st.caption(
        "Enter your own company, voice, personas, and goals. Saved strictly to your owned workspace "
        f"and retained to your isolated Hindsight bank (`{ws.bank_id}`)."
    )
    with st.form("tab_setup_profile_form"):
        c1, c2 = st.columns(2)
        owner_name = c1.text_input("Your Name", value=profile.owner_name or user.display_name)
        company_name = c2.text_input("Company / Brand Name", value=profile.company_name)
        product_summary = st.text_area(
            "What does your product/company do?",
            value=profile.product_summary,
            height=80,
        )
        c3, c4 = st.columns(2)
        personas_str = c3.text_input(
            "Target Personas (comma-separated)",
            value=", ".join(profile.target_personas),
        )
        topics_str = c4.text_input(
            "Core Content Topics (comma-separated)",
            value=", ".join(profile.core_topics),
        )
        channels = st.multiselect(
            "Active Channels",
            ["linkedin", "blog", "email"],
            default=[c for c in profile.channels if c in {"linkedin", "blog", "email"}] or ["linkedin", "blog", "email"],
        )
        primary_goal = st.text_input("Primary Content Goal", value=profile.primary_goal)
        voice_rules_str = st.text_area(
            "Brand Voice Rules (one per line)",
            value="\n".join(profile.voice_rules),
            height=80,
        )
        banned_str = st.text_input(
            "Banned Phrases / Words to Avoid (comma-separated)",
            value=", ".join(profile.banned_phrases),
        )
        save_btn = st.form_submit_button("Save Brand Profile & Retain to Hindsight", type="primary")

    if save_btn:
        try:
            _require_workspace_owner(db, ws.slug, user)
            clean_owner = validate_text_field(owner_name or user.display_name, field_name="Your Name", max_len=80)
            clean_company = validate_text_field(company_name, field_name="Company / Brand Name", max_len=100)
            clean_summary = validate_text_field(product_summary, field_name="Product Summary", max_len=1500)
            clean_goal = validate_text_field(
                primary_goal or "Drive qualified conversions", field_name="Primary Content Goal", max_len=240
            )

            updated = WorkspaceProfile(
                workspace_slug=ws.slug,
                bank_id=ws.bank_id,
                owner_name=clean_owner,
                company_name=clean_company,
                product_summary=clean_summary,
                target_personas=_parse_csv_list(personas_str) or ["Target Buyer"],
                channels=channels or ["linkedin", "blog", "email"],
                voice_rules=[
                    validate_text_field(line, field_name="Voice rule", max_len=300)
                    for line in voice_rules_str.splitlines()
                    if line.strip()
                ][:15]
                or ["Clear, helpful, practical"],
                banned_phrases=_parse_csv_list(banned_str),
                primary_goal=clean_goal,
                core_topics=_parse_csv_list(topics_str) or ["product workflows"],
                created_at=profile.created_at or datetime.now(timezone.utc).isoformat(),
                is_demo=False,
            )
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
                    document_id=f"brand-guide-{ws.slug}",
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    synthetic=False,
                    retain_async=False,
                )
            db.save_owned_profile(workspace_id=ws.workspace_id, owner_user_id=user.user_id, profile=updated)
            _record_event("brand_profile", f"Saved brand guide for {updated.company_name}", outcome)
            st.success(f"Brand profile saved for **{updated.company_name}**.")
            st.rerun()
        except (SecurityValidationError, AuthorizationError, MemoryServiceError) as exc:
            st.error(str(exc))


def _render_prediction_recorder(
    db: ContentMemoryDB,
    user: UserAccount,
    ws: WorkspaceRecord,
    store: ContentMemoryStore,
    res: AgentResponse,
    known_posts: list[dict[str, Any]],
) -> None:
    cand = res.prediction_candidate
    if not cand or res.empty_bank or res.memory_unavailable or ws.profile.is_demo:
        return

    medians = compute_channel_medians(known_posts)
    ch = str(cand.get("channel", "linkedin")).lower()
    if ch not in {"linkedin", "blog", "email"}:
        ch = "linkedin"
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
        try:
            _require_workspace_owner(db, ws.slug, user)
            doc_ids = [m.document_id for m in res.recalled_memories if m.document_id][:6]
            ev_summary = "; ".join(doc_ids) if doc_ids else "Hindsight memory bank"
            default_persona = ws.profile.target_personas[0] if ws.profile.target_personas else "Target Buyer"
            default_topic = ws.profile.core_topics[0] if ws.profile.core_topics else "core topic"
            rec = create_prediction_record(
                channel=ch,
                format_name=str(cand.get("format", "how-to"))[:40],
                topic=str(cand.get("topic", default_topic))[:120],
                persona=str(cand.get("persona", default_persona))[:80],
                title_or_angle=str(cand.get("title_or_angle", st.session_state.last_query[:80]))[:200],
                medians=medians,
                metric_name=metric_name,
                target_value=target_num,
                statement=str(cand.get("statement") or "")[:400],
                evidence_doc_ids=doc_ids,
                evidence_summary=ev_summary,
                synthetic=False,
            )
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
            db.upsert_prediction(workspace_id=ws.workspace_id, owner_user_id=user.user_id, record=rec)
            _record_event("prediction", f"Recorded {rec.prediction_id}", outcome)
            st.success(f"Prediction `{rec.prediction_id}` saved to your Scorecard and retained to Hindsight.")
        except (AuthorizationError, MemoryServiceError) as exc:
            st.error(str(exc))


def _render_why_this_panel(res: AgentResponse) -> None:
    st.markdown("### Why this? (Your Hindsight Memory Evidence)")
    if res.warnings:
        for w in res.warnings:
            st.warning(w)

    if res.empty_bank:
        st.info("Your workspace bank has 0 retained documents right now. Add your Brand Profile or log your own posts.")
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
    db: ContentMemoryDB, user: UserAccount, ws: WorkspaceRecord, store: ContentMemoryStore
) -> None:
    if ws.profile.is_demo:
        return
    with st.expander("Give Feedback on This Plan / Draft (Retained to Your Hindsight Bank)", expanded=False):
        with st.form("inline_feedback_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            decision = c1.selectbox("Decision", ["approved", "edited", "rejected"])
            channel = c2.selectbox("Channel", ["linkedin", "blog", "email"])
            topic = c3.text_input("Topic", value=ws.profile.core_topics[0] if ws.profile.core_topics else "")
            reviewer = st.text_input("Reviewer", value=ws.profile.owner_name or user.display_name)
            draft_title = st.text_input("Draft / Plan Summary", value=st.session_state.last_query[:120])
            reason = st.text_area("Reason (what worked, what to change, or why rejected)")
            actionable_rule = st.text_input("Rule for future drafts (optional)")
            submitted = st.form_submit_button("Retain Feedback to My Memory")

        if submitted:
            try:
                _require_workspace_owner(db, ws.slug, user)
                clean_ch = validate_channel(channel)
                clean_topic = validate_text_field(topic or "general", field_name="Topic", max_len=100)
                clean_reviewer = validate_text_field(reviewer or user.display_name, field_name="Reviewer", max_len=80)
                clean_title = validate_text_field(draft_title or "Planner draft", field_name="Draft summary", max_len=200)
                clean_reason = validate_text_field(reason, field_name="Reason", min_len=3, max_len=1500)
                clean_rule = validate_text_field(actionable_rule or clean_reason, field_name="Rule", max_len=500)

                fb_id = f"fb-ui-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:5]}"
                outcome = store.retain_editor_feedback(
                    {
                        "feedback_id": fb_id,
                        "synthetic": False,
                        "decision": decision,
                        "channel": clean_ch,
                        "topic": clean_topic,
                        "reviewer": clean_reviewer,
                        "reviewed_at": datetime.now(timezone.utc).isoformat(),
                        "draft_title": clean_title,
                        "reason": clean_reason,
                        "actionable_rule": clean_rule,
                    },
                    retain_async=False,
                )
                _record_event("feedback", f"{decision.upper()} ({clean_ch}): {clean_reason[:80]}", outcome)
                st.success(f"Feedback retained (`{outcome.document_id}`, status=`{outcome.learned_status}`).")
            except (SecurityValidationError, AuthorizationError, MemoryServiceError) as exc:
                st.error(str(exc))


def _render_planner_tab(
    db: ContentMemoryDB,
    user: UserAccount,
    ws: WorkspaceRecord,
    store: ContentMemoryStore,
    agent: ContentMemoryAgent,
    known_posts: list[dict[str, Any]],
) -> None:
    brand_label = ws.profile.company_name or ws.slug
    st.subheader(f"Weekly Content Planner & Drafts — {brand_label}")
    st.caption("Compare generic B2B advice (Memory OFF) against your workspace's Hindsight memory (Memory ON).")

    sample_topic = ws.profile.core_topics[0] if ws.profile.core_topics else "our product's core use case"
    sample_persona = ws.profile.target_personas[0] if ws.profile.target_personas else "our target buyer"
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
        max_chars=1200,
    )
    col_btn1, col_btn2 = st.columns([2, 3])
    compare_mode = col_btn1.radio(
        "Run mode",
        ["Side-by-side (Memory OFF + ON)", "Memory ON only"],
        horizontal=True,
    )
    run_clicked = col_btn2.button("Run ContentMemory", type="primary", use_container_width=True)

    if run_clicked:
        try:
            clean_query = validate_text_field(query, field_name="Prompt", min_len=3, max_len=1200)
            if not ws.profile.is_demo:
                _require_workspace_owner(db, ws.slug, user)
            db.check_and_record_rate_limit(
                actor_key=user.user_id,
                action="planner_run",
                max_attempts=12,
                window_seconds=300,
            )
            st.session_state.last_query = clean_query
            if compare_mode.startswith("Side-by-side"):
                with st.spinner("Running Memory OFF (generic baseline)..."):
                    st.session_state.off_response = agent.run(clean_query, memory_enabled=False)
            else:
                st.session_state.off_response = None

            with st.spinner(f"Running Memory ON (recalling `{ws.bank_id}`)..."):
                st.session_state.on_response = agent.run(clean_query, memory_enabled=True)
        except (SecurityValidationError, AuthorizationError, RateLimitExceededError) as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"Agent execution failed: {exc}")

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
            _render_prediction_recorder(db, user, ws, store, on_res, known_posts)
            st.divider()
            _render_why_this_panel(on_res)
            _render_inline_feedback_box(db, user, ws, store)


def _render_feedback_and_results_tab(
    db: ContentMemoryDB,
    user: UserAccount,
    ws: WorkspaceRecord,
    store: ContentMemoryStore,
    known_posts: list[dict[str, Any]],
) -> None:
    if ws.profile.is_demo:
        st.info("Read-only FlowDesk showcase. Switch back to your own workspace to log feedback or upload data.")
        return

    left_col, right_col = st.columns(2)

    with left_col:
        st.subheader("Editor Feedback (Approve / Edit / Reject)")
        with st.form("standalone_feedback_form", clear_on_submit=True):
            decision = st.selectbox("Decision", ["approved", "edited", "rejected"], key="fb_dec")
            channel = st.selectbox("Channel", ["linkedin", "blog", "email"], key="fb_ch")
            topic = st.text_input("Topic", value=ws.profile.core_topics[0] if ws.profile.core_topics else "", key="fb_topic")
            reviewer = st.text_input("Reviewer", value=ws.profile.owner_name or user.display_name, key="fb_rev")
            draft_title = st.text_input("Draft Title / Hook", key="fb_title")
            reason = st.text_area("Why was it approved, edited, or rejected?", key="fb_reason")
            rule = st.text_input("Actionable rule for future drafts", key="fb_rule")
            if st.form_submit_button("Retain Editor Feedback", type="primary"):
                try:
                    _require_workspace_owner(db, ws.slug, user)
                    clean_ch = validate_channel(channel)
                    clean_topic = validate_text_field(topic or "general", field_name="Topic", max_len=100)
                    clean_rev = validate_text_field(reviewer or user.display_name, field_name="Reviewer", max_len=80)
                    clean_title = validate_text_field(draft_title, field_name="Draft title", max_len=200)
                    clean_reason = validate_text_field(reason, field_name="Reason", min_len=3, max_len=1500)
                    clean_rule = validate_text_field(rule or clean_reason, field_name="Rule", max_len=500)

                    fb_id = f"fb-ui-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:5]}"
                    store.ensure_bank()
                    outcome = store.retain_editor_feedback(
                        {
                            "feedback_id": fb_id,
                            "synthetic": False,
                            "decision": decision,
                            "channel": clean_ch,
                            "topic": clean_topic,
                            "reviewer": clean_rev,
                            "reviewed_at": datetime.now(timezone.utc).isoformat(),
                            "draft_title": clean_title,
                            "reason": clean_reason,
                            "actionable_rule": clean_rule,
                        },
                        retain_async=False,
                    )
                    _record_event("feedback", f"{decision.upper()}: {clean_title}", outcome)
                    st.success(f"Retained `{outcome.document_id}` ({outcome.learned_status}).")
                except (SecurityValidationError, AuthorizationError, MemoryServiceError) as exc:
                    st.error(str(exc))

    with right_col:
        st.subheader("Log Your Published Content & Performance")
        with st.form("log_single_post_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            post_id = c1.text_input("Post ID", value=f"post-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M')}")
            pub_date = c2.text_input("Publish Date (ISO YYYY-MM-DD)", value=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
            c3, c4, c5 = st.columns(3)
            channel = c3.selectbox("Channel", ["linkedin", "blog", "email"], key="log_ch")
            fmt = c4.selectbox("Format", ["how-to", "teardown", "case-study", "comparison", "announcement", "opinion", "newsletter"])
            persona = c5.text_input("Target Persona", value=ws.profile.target_personas[0] if ws.profile.target_personas else "")
            topic = st.text_input("Topic", value=ws.profile.core_topics[0] if ws.profile.core_topics else "", key="log_topic")
            title = st.text_input("Title / Headline")
            subject_line = st.text_input("Email Subject Line (optional)")
            summary = st.text_area("Post Summary / Key Takeaway")

            m1, m2, m3, m4, m5 = st.columns(5)
            impressions = m1.number_input("Impressions", min_value=0, value=0, step=100)
            open_rate = m2.number_input("Open %", min_value=0.0, max_value=100.0, value=0.0, step=0.5)
            clicks = m3.number_input("Clicks", min_value=0, value=0, step=10)
            eng_rate = m4.number_input("Eng %", min_value=0.0, max_value=100.0, value=0.0, step=0.1)
            conversions = m5.number_input("Conversions", min_value=0, value=0, step=1)
            notes = st.text_input("Outcome Notes (optional)")

            ledger = db.list_predictions(workspace_id=ws.workspace_id, owner_user_id=user.user_id)
            pending_preds = [r for r in ledger if r.status == "pending"]
            pred_options = ["(None — log post only)"] + [
                f"{r.prediction_id} | {r.channel} {r.metric_name}>={r.target_value} | {r.topic}"
                for r in pending_preds
            ]
            selected_pred_label = st.selectbox("Evaluate Pending Prediction (optional)", pred_options)

            if st.form_submit_button("Log & Retain Results", type="primary"):
                try:
                    _require_workspace_owner(db, ws.slug, user)
                    clean_pid = validate_post_id(post_id)
                    clean_date = validate_publish_date(pub_date)
                    clean_ch = validate_channel(channel)
                    clean_title = validate_text_field(title, field_name="Title", max_len=240)
                    clean_summary = validate_text_field(summary, field_name="Summary", max_len=2000)
                    clean_topic = validate_text_field(topic or "general", field_name="Topic", max_len=100)
                    clean_persona = validate_text_field(persona or "General Buyer", field_name="Target Persona", max_len=80)
                    clean_subject = validate_text_field(subject_line, field_name="Subject line", min_len=0, max_len=200) if subject_line.strip() else ""
                    clean_notes = validate_text_field(notes, field_name="Notes", min_len=0, max_len=500) if notes.strip() else ""

                    tier = "top-performer" if conversions >= 8 or eng_rate >= 4.0 else ("underperformer" if conversions <= 1 and eng_rate < 1.5 else "median")
                    post_payload = {
                        "post_id": clean_pid,
                        "synthetic": False,
                        "channel": clean_ch,
                        "format": fmt,
                        "topic": clean_topic,
                        "persona": clean_persona,
                        "author": ws.profile.owner_name or user.display_name,
                        "published_at": clean_date,
                        "title": clean_title,
                        "subject_line": clean_subject,
                        "hook": "",
                        "summary": clean_summary,
                        "metrics": {
                            "impressions": int(impressions),
                            "open_rate": float(open_rate) if clean_ch == "email" and open_rate > 0 else None,
                            "clicks": int(clicks),
                            "engagement_rate": float(eng_rate),
                            "conversions": int(conversions),
                        },
                        "performance_tier": tier,
                        "notes": clean_notes,
                    }

                    store.ensure_bank()
                    outcome = store.retain_published_post(post_payload, retain_async=False)
                    db.upsert_posts(workspace_id=ws.workspace_id, owner_user_id=user.user_id, posts=[post_payload])
                    _record_event("post_results", f"{clean_pid} ({clean_ch}, conv={conversions})", outcome)
                    st.success(f"Retained `{outcome.document_id}` ({outcome.learned_status}) and saved to database.")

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
                                evaluate_prediction(rec, actual_value=actual_val, linked_post_id=clean_pid, notes=clean_notes)
                                db.upsert_prediction(workspace_id=ws.workspace_id, owner_user_id=user.user_id, record=rec)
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
                                    linked_post_id=clean_pid,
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
                except (SecurityValidationError, AuthorizationError, MemoryServiceError) as exc:
                    st.error(str(exc))

        st.markdown("#### Bulk Upload Your Posts / Metrics CSV (max 2 MB / 1,000 rows)")
        st.download_button(
            "Download Blank CSV Template",
            data=BLANK_POSTS_CSV_TEMPLATE,
            file_name="contentmemory_posts_template.csv",
            mime="text/csv",
        )
        csv_kind = st.radio("CSV type", ["Posts + Metrics CSV", "Metrics Update CSV"], horizontal=True)
        uploaded = st.file_uploader("Upload your CSV file", type=["csv"])
        if uploaded is not None:
            try:
                raw_csv = validate_csv_upload(uploaded.getvalue())
            except SecurityValidationError as exc:
                st.error(str(exc))
                return

            existing_ids = {str(p.get("post_id")) for p in known_posts if p.get("post_id")}
            parsed = (
                parse_posts_csv(raw_csv, existing_post_ids=existing_ids)
                if csv_kind.startswith("Posts")
                else parse_metrics_csv(raw_csv)
            )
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
                    _require_workspace_owner(db, ws.slug, user)
                    store.ensure_bank()
                    if csv_kind.startswith("Posts"):
                        items = [store.build_post_item(row) for row in parsed.valid_rows]
                        res = store.retain_batch(items, retain_async=False)
                        db.upsert_posts(workspace_id=ws.workspace_id, owner_user_id=user.user_id, posts=parsed.valid_rows)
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
                        st.success(f"Retained {count} metric update(s).")
                except (AuthorizationError, MemoryServiceError) as exc:
                    st.error(str(exc))


def _render_scorecard_tab(
    db: ContentMemoryDB,
    user: UserAccount,
    ws: WorkspaceRecord,
    store: ContentMemoryStore,
    known_posts: list[dict[str, Any]],
) -> None:
    st.subheader("Self-Scoring Scorecard — Honest Hit Rate Over Time")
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
        st.info("No posts logged in this workspace yet.")

    if ws.profile.is_demo:
        from contentmemory.predictions import load_ledger

        ledger = load_ledger()
    else:
        ledger = db.list_predictions(workspace_id=ws.workspace_id, owner_user_id=user.user_id)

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
    if pending and not ws.profile.is_demo:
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
                try:
                    _require_workspace_owner(db, ws.slug, user)
                    clean_linked = validate_post_id(linked_post) if linked_post.strip() else None
                    clean_notes = validate_text_field(eval_notes, field_name="Evaluation notes", min_len=0, max_len=500) if eval_notes.strip() else ""
                    pid = chosen_label.split(" | ", 1)[0]
                    for rec in ledger:
                        if rec.prediction_id == pid:
                            evaluate_prediction(rec, actual_value=float(actual_val), linked_post_id=clean_linked, notes=clean_notes)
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
                                linked_post_id=clean_linked,
                                synthetic=False,
                                retain_async=False,
                            )
                            db.upsert_prediction(workspace_id=ws.workspace_id, owner_user_id=user.user_id, record=rec)
                            _record_event("prediction_eval", f"{rec.prediction_id}: {rec.status.upper()}", out)
                            st.rerun()
                            break
                except (SecurityValidationError, AuthorizationError, MemoryServiceError) as exc:
                    st.error(str(exc))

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


def _render_learned_tab(
    db: ContentMemoryDB, user: UserAccount, ws: WorkspaceRecord, store: ContentMemoryStore
) -> None:
    st.subheader(f"What I've Learned (`{store.bank_id}`)")
    st.caption("Mental models synthesize asynchronously from your workspace's Hindsight memories.")

    c1, c2 = st.columns([1, 1])
    if c1.button("Refresh Mental Models", type="primary"):
        try:
            if not ws.profile.is_demo:
                _require_workspace_owner(db, ws.slug, user)
            else:
                _require_admin(user)
            db.check_and_record_rate_limit(
                actor_key=user.user_id,
                action="mental_model_refresh",
                max_attempts=6,
                window_seconds=600,
            )
            op_map = store.refresh_mental_models(mode="full")
            for mm_id, op_id in op_map.items():
                st.session_state.pending_ops[op_id] = f"refresh:{mm_id}"
            st.info(f"Queued {len(op_map)} background refresh operation(s).")
        except (AuthorizationError, RateLimitExceededError, MemoryServiceError) as exc:
            st.error(str(exc))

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
        st.info("No mental models built yet. Retain your brand profile or posts first.")
    else:
        for mm in states:
            badge = {
                "ready": "READY",
                "stale_needs_refresh": "STALE — REFRESH RECOMMENDED",
                "pending_initial_build": "PENDING INITIAL BUILD",
                "refresh_failed": "REFRESH FAILED",
            }[mm.status]
            with st.expander(f"{mm.name} (`{mm.id}`) — [{badge}]", expanded=(mm.id in {"what-performs", "brand-voice"} and bool(mm.content))):
                st.caption(f"Last refreshed: `{mm.last_refreshed_at or 'never'}` | Stale flag: `{mm.is_stale}`")
                if mm.content:
                    st.markdown(mm.content)
                else:
                    st.info("No synthesized content yet.")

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


def _render_admin_tab(
    db: ContentMemoryDB, user: UserAccount, settings: Settings, store: ContentMemoryStore
) -> None:
    _require_admin(user)
    st.subheader("Admin Controls — Bank Operations & Database Backups")
    st.write(f"- **Active Bank ID:** `{settings.bank_id}`")
    st.write(f"- **Groq Model:** `{settings.groq_model}`")

    c1, c2 = st.columns(2)
    if c1.button("Provision / Re-sync Bank Template"):
        try:
            _require_admin(user)
            info = store.ensure_bank()
            st.success(f"Bank template synced: {info}")
        except (AuthorizationError, MemoryServiceError) as exc:
            st.error(str(exc))

    if c2.button("Create & Verify Database Backup"):
        try:
            _require_admin(user)
            bkp_path = create_sqlite_backup(db_path=db.db_path)
            res = verify_backup_restore(bkp_path, source_db_path=db.db_path)
            if res.integrity_ok:
                st.success(
                    f"Backup created & restore verified (`{bkp_path.name}`) — "
                    f"integrity=OK, counts={res.restored_counts}"
                )
            else:
                st.error(f"Backup restore verification failed: {res}")
        except Exception as exc:
            st.error(f"Backup failed: {exc}")

    try:
        directives = store.list_directives()
        st.markdown("#### Active Hindsight Directives")
        for d in directives:
            st.write(f"- **{d['name']}** (priority={d['priority']}, active={d['is_active']}): {d['content']}")
    except MemoryServiceError as exc:
        st.error(f"Could not load directives: {exc}")


def _render_workspace_sidebar(
    db: ContentMemoryDB, user: UserAccount, base_settings: Settings
) -> WorkspaceRecord | None:
    with st.sidebar:
        st.write(f"**Signed in:** `{user.username}` ({user.role})")
        if st.button("Sign Out"):
            st.session_state.auth_user_id = ""
            st.session_state.active_workspace_slug = ""
            st.session_state.demo_mode = False
            _reset_workspace_session()
            st.rerun()

        st.divider()
        st.header("Your Workspaces")
        owned = db.list_owned_workspaces(user.user_id)
        owned_slugs = [w.slug for w in owned]
        if owned_slugs:
            idx = (
                owned_slugs.index(st.session_state.active_workspace_slug) + 1
                if st.session_state.active_workspace_slug in owned_slugs
                else 0
            )
            chosen = st.selectbox("Switch your workspace", ["(select workspace)"] + owned_slugs, index=idx)
            if chosen != "(select workspace)" and chosen != st.session_state.active_workspace_slug:
                st.session_state.active_workspace_slug = chosen
                st.session_state.demo_mode = False
                _reset_workspace_session()
                st.rerun()

        with st.form("create_or_open_ws_form"):
            raw_slug = st.text_input("Create or open workspace", placeholder="e.g., acme-saas")
            if st.form_submit_button("Start / Open My Workspace", type="primary"):
                try:
                    ws = db.create_or_open_owned_workspace(slug=raw_slug, owner_user_id=user.user_id)
                    try:
                        ws_store = ContentMemoryStore(replace(base_settings, bank_id=ws.bank_id))
                        ws_store.ensure_bank()
                    except MemoryServiceError as exc:
                        st.warning(f"Workspace created; Hindsight sync warning: {exc}")
                    st.session_state.active_workspace_slug = ws.slug
                    st.session_state.demo_mode = False
                    _reset_workspace_session()
                    st.rerun()
                except (SecurityValidationError, RateLimitExceededError) as exc:
                    st.error(str(exc))

        if user.role == "admin":
            st.divider()
            demo_toggle = st.checkbox(
                "Admin: Preview FlowDesk Demo Showcase",
                value=st.session_state.demo_mode,
            )
            if demo_toggle != st.session_state.demo_mode:
                st.session_state.demo_mode = demo_toggle
                _reset_workspace_session()
                st.rerun()

        if st.session_state.demo_mode and user.role == "admin":
            demo_paths = get_workspace_paths("flowdesk-demo", is_demo=True)
            demo_profile = load_workspace_profile(demo_paths)
            return WorkspaceRecord(
                workspace_id="demo-flowdesk",
                slug="flowdesk-demo",
                owner_user_id=user.user_id,
                bank_id=demo_paths.bank_id,
                profile=demo_profile,
            )

        if st.session_state.active_workspace_slug:
            try:
                return db.get_owned_workspace(
                    slug=st.session_state.active_workspace_slug,
                    owner_user_id=user.user_id,
                )
            except AuthorizationError as exc:
                st.error(str(exc))
                st.session_state.active_workspace_slug = ""
        return None


def main() -> None:
    _init_session_state()
    base_settings = load_settings()
    db = _get_db()

    st.title("ContentMemory — Personal Content Strategy Agent")
    st.caption("Authenticated, per-user Hindsight memory · Groq (`openai/gpt-oss-120b`)")

    user = _render_auth_gate(db)
    if user is None:
        return

    ws = _render_workspace_sidebar(db, user, base_settings)
    if ws is None:
        st.info("Create or select one of your own workspaces in the sidebar (or below) to begin.")
        with st.form("landing_ws_form"):
            new_ws = st.text_input("Workspace / Brand ID", placeholder="e.g., nova-cloud")
            if st.form_submit_button("Create My Private Workspace", type="primary"):
                try:
                    ws_rec = db.create_or_open_owned_workspace(slug=new_ws, owner_user_id=user.user_id)
                    try:
                        ws_store = ContentMemoryStore(replace(base_settings, bank_id=ws_rec.bank_id))
                        ws_store.ensure_bank()
                    except MemoryServiceError as exc:
                        st.warning(f"Workspace initialized; Hindsight sync warning: {exc}")
                    st.session_state.active_workspace_slug = ws_rec.slug
                    st.session_state.demo_mode = False
                    _reset_workspace_session()
                    st.rerun()
                except (SecurityValidationError, RateLimitExceededError) as exc:
                    st.error(str(exc))
        return

    ws_settings = replace(base_settings, bank_id=ws.bank_id)
    try:
        store = ContentMemoryStore(ws_settings)
        if ws.profile.is_demo:
            demo_paths = get_workspace_paths("flowdesk-demo", is_demo=True)
            known_posts = load_workspace_posts(demo_paths)
            posts_provider = lambda: load_workspace_posts(demo_paths)  # noqa: E731
        else:
            known_posts = db.list_posts(workspace_id=ws.workspace_id, owner_user_id=user.user_id)
            posts_provider = lambda: db.list_posts(workspace_id=ws.workspace_id, owner_user_id=user.user_id)  # noqa: E731

        agent = ContentMemoryAgent(ws_settings, store=store, posts_provider=posts_provider)
    except (MemoryServiceError, AgentConfigurationError) as exc:
        st.error(f"Startup configuration error: {exc}")
        return

    with st.sidebar:
        st.divider()
        st.write(f"**Workspace:** `{ws.slug}`")
        st.write(f"**Hindsight Bank:** `{ws.bank_id}`")
        st.write(f"**Brand:** {ws.profile.company_name or '(not set yet)'}")
        st.write(f"**Your Logged Posts:** `{len(known_posts)}`")
        try:
            docs_meta = store.list_documents_summary(limit=5)
            st.metric("Hindsight Documents", docs_meta["total"])
        except MemoryServiceError:
            st.error("Hindsight Unreachable")
        if st.session_state.pending_ops:
            st.warning(f"Pending background jobs: {len(st.session_state.pending_ops)}")

    tab_names = [
        "Planner & Drafts (OFF vs ON)",
        "Brand Setup (Your Info)",
        "Feedback & Log Results",
        "Self-Scorecard (Hit / Miss)",
        "What I've Learned",
    ]
    if user.role == "admin":
        tab_names.append("Admin: Health & Backups")

    tabs = st.tabs(tab_names)
    with tabs[0]:
        _render_planner_tab(db, user, ws, store, agent, known_posts)
    with tabs[1]:
        if ws.profile.is_demo:
            st.info("Switch to your own workspace to edit your personal brand profile.")
        else:
            _render_brand_profile_form(db, user, ws, store)
    with tabs[2]:
        _render_feedback_and_results_tab(db, user, ws, store, known_posts)
    with tabs[3]:
        _render_scorecard_tab(db, user, ws, store, known_posts)
    with tabs[4]:
        _render_learned_tab(db, user, ws, store)
    if user.role == "admin":
        with tabs[5]:
            _render_admin_tab(db, user, ws_settings, store)


if __name__ == "__main__":
    main()
