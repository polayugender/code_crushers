# How ContentMemory Uses Hindsight Memory

This document details how **ContentMemory** integrates Hindsight Cloud (`hindsight-client==1.3.2`) as its persistent, self-improving memory engine, with exact code references.

---

## 1. Bank Provisioning & Templates (`agent/content-strategist/bank-template.json`, `src/contentmemory/memory.py`)

Each brand gets an isolated Hindsight bank (`flowdesk-content-memory` by default, configured via `CONTENTMEMORY_BANK_ID` in `src/contentmemory/config.py`).

- **Declarative Template:** `agent/content-strategist/bank-template.json` defines:
  - `retain_extraction_mode: "custom"` + `retain_custom_instructions` preserving metrics, dates, channels, named personas (`Priya`, `Arjun`), and editor rejection reasons.
  - Evidence-driven strategist disposition (`disposition_skepticism=4`, `disposition_literalism=4`, `disposition_empathy=3`).
  - `enable_observations: true` with `observations_mission` for cross-post pattern consolidation.
  - `enable_text_search`, `enable_temporal_retrieval`, `enable_graph_retrieval`, and `enable_reranking` enabled.
- **Idempotent Import:** `ContentMemoryStore.ensure_bank()` (`src/contentmemory/memory.py`) parses `BankTemplateManifest.from_dict(...)` and calls `BankTemplatesApi.import_bank_template(...)`, syncing mental model tag scopes via `client.aupdate_mental_model(...)` so mental models synthesize across the entire brand bank.

---

## 2. Retain (`ContentMemoryStore.retain_*`)

All retained memories use real ISO-8601 `timestamp` values, deterministic `document_id` strings (preventing duplicates on re-runs), descriptive `context`, structured `metadata`, and `namespace:value` `tags`:

| Memory Kind | Method (`src/contentmemory/memory.py`) | Document ID Pattern | Key Tags |
|---|---|---|---|
| Brand Guidelines | `retain_brand_guideline` | `brand-guide-*` | `kind:brand-voice`, `channel:*`, `data:synthetic` |
| Published Posts & Metrics | `retain_published_post` / `build_post_item` / `retain_batch` | `post-<post_id>` | `kind:post`, `kind:performance`, `channel:*`, `format:*`, `topic:*`, `persona:*`, `tier:*` |
| Editor Feedback | `retain_editor_feedback` / `build_feedback_item` | `feedback-<feedback_id>` | `kind:feedback`, `feedback:approved\|edited\|rejected`, `channel:*`, `topic:*` |
| Campaign Decisions | `retain_campaign_decision` | `decision-<decision_id>` | `kind:decision`, `channel:*`, `topic:*` |
| Audience Comments | `retain_audience_comment` | `comment-<comment_id>` | `kind:comment`, `channel:*`, `persona:*`, `topic:*` |
| Predictions & Lessons | `retain_prediction` / `retain_lesson` | `prediction-<id>` / `lesson-<id>` | `kind:prediction` / `kind:lesson`, `outcome:hit\|miss` |

- **Email Subject & Open Rate Support:** `build_post_item` preserves `subject_line`, character length, and `open_rate` inside both text and metadata so Hindsight discovers subject-line length patterns.
- **Async Awareness:** `RetainOutcome` records `is_async`, `operation_id`, `operation_ids`, and `learned_status` (`"retained"` vs `"queued_background"`).

---

## 3. Recall (`ContentMemoryStore.recall` & `RecallToolArgs`)

Before recommending a weekly plan or drafting copy, `ContentMemoryAgent` (`src/contentmemory/agent.py`) calls `recall_content_memory` (which wraps `ContentMemoryStore.recall` → `client.arecall(...)`):

- Uses multi-strategy retrieval (`budget="mid"`, optional `tags` filtering for `channel:*` and `kind:*` with `tags_match="all"` or `"any"`).
- If a filtered recall returns `0` results (e.g., on an early-stage bank with brand voice + feedback but no posts yet), the agent retries unfiltered so brand rules are never missed.
- Returns `RecalledMemory` objects containing `id`, `text`, `memory_type` (`world` / `observation`), `document_id`, `occurred_start`, `tags`, and relevance `score`, which directly power the Streamlit **"Why this?"** panel (`_render_why_this_panel` in `app.py`).
- **Resilience:** `404` on a missing bank returns `[]`; connection/network errors raise `MemoryServiceError`, triggering `hindsight_unreachable_fallback` without inventing metrics.

---

## 4. Reflect (`ContentMemoryStore.reflect` & `ReflectToolArgs`)

For strategic synthesis (`"What should we publish next week on LinkedIn, and why?"`), `ContentMemoryAgent` calls `reflect_on_strategy` (wrapping `ContentMemoryStore.reflect` → `client.areflect(..., include_facts=True)`):

- Extracts `ReflectResponse.text` plus `based_on` provenance (`memories_used`, `mental_models_used`, `directives_applied`).
- In `_run_plain_fallback` (`src/contentmemory/agent.py`), if tool calling exceeds `max_tool_errors` or `max_tool_rounds` or hits Groq `BadRequestError`, Python invokes `store.recall(...)` and `store.reflect(...)` directly and passes their outputs into a non-tool Groq completion.

---

## 5. Mental Models & Background Readiness (`get_mental_model_states`)

Four living mental models are configured in `agent/content-strategist/bank-template.json`:

1. `brand-voice` — **Brand Voice**
2. `what-performs` — **What Performs**
3. `topic-coverage-and-gaps` — **Topic Coverage and Gaps**
4. `audience-preferences` — **Audience Preferences**

Because Hindsight consolidates observations and refreshes mental models asynchronously:
- `ContentMemoryStore.refresh_mental_models` triggers `client.arefresh_mental_model` and returns `{model_id: operation_id}`.
- `wait_for_operations` polls `OperationsApi.get_operation_status` until terminal status (`completed`, `failed`, `cancelled`) or timeout.
- `get_mental_model_states()` inspects `last_refreshed_at`, `last_refresh_failed_at`, `is_stale`, and non-empty `content` to classify each model honestly as `ready`, `pending_initial_build`, `stale_needs_refresh`, or `refresh_failed`—exposed directly in Streamlit's **"What I've Learned"** tab (`_render_learned_tab` in `app.py`).

---

## 6. Directives

Four active directives live in `agent/content-strategist/bank-template.json` and are listed in Streamlit's **"Bank Health & Directives"** tab via `ContentMemoryStore.list_directives()`:

1. `no-unflagged-recent-repeats` (priority 10)
2. `never-invent-metrics` (priority 10)
3. `evidence-before-recommendations` (priority 8)
4. `respect-brand-voice-and-feedback` (priority 8)
