# Content Drafts — BIJJULA SRINEESH REDDY

**Chosen Title (<= 10 words, mentions Hindsight):**  
`How I Wired Hindsight Mental Models Without Stale Memory`

---

## 1. Technical Article (Publish on Dev.to / Medium / Hashnode)

# How I Wired Hindsight Mental Models Without Stale Memory

When an agent learns asynchronously in the background, the easiest bug to ship is a UI lie: showing `"Learned!"` the instant a `POST` returns `200`, even though consolidation and mental-model synthesis have not finished yet. While building the memory engine for **ContentMemory** (https://github.com/polayugender/code_crushers), I hit that exact race condition—plus a subtle mental-model scope bug that returned empty syntheses with `200 OK`.

Here is how we wired [Hindsight](https://github.com/vectorize-io/hindsight) across `retain`, `recall`, `reflect`, and mental models so every readiness badge in our app reflects real server state.

## Architecture: One Bank, Four Mental Models, Four Directives

ContentMemory models a B2B SaaS marketing team (**FlowDesk**) that publishes across `blog`, `linkedin`, and `email`. Everything lives inside one isolated Hindsight memory bank defined declaratively in `agent/content-strategist/bank-template.json`:

- **4 Mental Models:** `brand-voice`, `what-performs`, `topic-coverage-and-gaps`, and `audience-preferences`.
- **4 Directives:** `no-unflagged-recent-repeats`, `never-invent-metrics`, `evidence-before-recommendations`, and `respect-brand-voice-and-feedback`.

Provisioning runs through `ContentMemoryStore.ensure_bank()` in `src/contentmemory/memory.py` using `BankTemplatesApi.import_bank_template(...)` from `hindsight-client` (`1.3.2`).

```python
resp = await api.import_bank_template(
    bank_id=self.bank_id,
    bank_template_manifest=manifest,
    dry_run=dry_run,
)
```

Why declarative templates instead of imperative `create_bank` + `create_mental_model` scripts? Because a single JSON manifest versions the strategist's disposition (`skepticism=4`, `literalism=4`, `empathy=3`), retention extraction instructions, mental models, and priority-ordered directives together. Any teammate can validate changes against Hindsight Cloud using `scripts/validate_phase1.py` (`dry_run=True`) before applying them to the shared brand bank.

## The Silent Scope Bug That `keep_trace` Caught

In our first template draft, I added convenience tags to each mental model—for example, `["kind:brand-voice", "kind:feedback"]` on `brand-voice` and `["kind:post", "kind:performance", "kind:lesson"]` on `what-performs`. When I triggered `refresh_mental_models()` and polled the background operation IDs, every operation reported `status=completed`—yet `content` came back as `""`.

Inspecting `get_mental_model(..., detail="full")` revealed the culprit inside Hindsight's `reflect_response.trace.warnings`:

> `"Nothing in this document's scope was readable, so the reflect loop was skipped and the document left as it is. Check the resolved scope — tags, tag_groups and fact_types all narrow it."`

No single retained document carried *all* those `kind:*` tags simultaneously, so the scope resolved to zero facts. Worse, when we removed `tags` in JSON, re-importing `bank-template.json` preserved the old tag list on already-created models. Fixing `ensure_bank()` meant explicitly syncing tag scopes after import:

```python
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
```

Once cleared, all four mental models immediately synthesized 4,600–5,300 characters of actionable strategy from our retained history.

## Handling Async Consolidation Honestly

In [agent memory](https://vectorize.io/what-is-agent-memory) systems, `retain` writes raw items, background consolidation builds observations, and mental-model refreshes re-synthesize standing questions. During bulk seeding (`scripts/seed_flowdesk.py`, 127 documents), we noticed a subtle timing behavior: if you refresh mental models immediately after `retain_batch`, the refresh completes, and then Hindsight's background observation consolidation finishes a moment later—automatically flipping `is_stale=True` on those mental models.

Instead of hiding that flag, `get_mental_model_states()` (`src/contentmemory/memory.py`) translates Hindsight's fields into four honest UI states:

```python
if m.last_refresh_failed_at and not m.last_refreshed_at:
    status = "refresh_failed"
elif not m.last_refreshed_at or not (m.content or "").strip():
    status = "pending_initial_build"
elif m.is_stale:
    status = "stale_needs_refresh"
else:
    status = "ready"
```

In Streamlit's **What I've Learned** tab (`app.py`), pending jobs are stored in `st.session_state.pending_ops` and checked explicitly via `OperationsApi.get_operation_status(...)`. Nothing is labeled `READY` until `content` is populated and `is_stale` is `False`.

## Wiring `recall` and `reflect` Together

Mental models summarize high-level patterns, but users still want exact citations. When a planning query runs:
- `reflect` (`client.areflect(..., include_facts=True)`) evaluates the question through all 4 mental models and active directives—for instance, catching that FlowDesk covered `ticket response time` within the last 30 days.
- `recall` (`client.arecall(...)`) fetches raw `RecalledMemory` facts and observations with `document_id` and `occurred_start` so the **"Why this?"** panel renders concrete proof behind every recommendation.

Check the [Hindsight docs](https://hindsight.vectorize.io/) for full details on `OperationsApi`, `MentalModelResponse`, and `BankTemplatesApi`.

## Before vs. After Results

- **Before (`tags` narrowed scope):** `refresh_mental_model` completed in 81ms with `content=""` and `reflect_skipped="no_sources_in_scope"`.
- **After (`tags=[]` synced + honest readiness):** `what-performs` (5,157 chars), `brand-voice` (5,278 chars), `audience-preferences` (4,839 chars), and `topic-coverage-and-gaps` (4,644 chars) all populated cleanly, and `reflect` independently surfaced our hidden LinkedIn format and email subject-length rules.

## Reusable Takeaways

1. **Always enable `keep_trace: true` in mental model triggers during development.** Without it, empty scope refreshes look indistinguishable from success.
2. **Surface `is_stale` and `operation_id` status in your UI.** Honest pending/stale badges build far more user trust than premature "Done!" toasts.
3. **Use `recall` alongside `reflect` for explainability.** Consolidated mental models give great synthesis, while `recall` preserves document-level citations for end users.
4. **Validate `bank-template.json` with `dry_run=True` against the live server.** Hindsight's server validation caught that `retain_custom_instructions` requires `retain_extraction_mode="custom"` before we ever seeded data.

---

## 2. LinkedIn Post (Under 800 Characters)

Async agent memory has a sneaky UI bug: returning `200 OK` and telling the user "Learned!" before background consolidation finishes.

While wiring Hindsight into ContentMemory, two details made the difference between a fragile script and a trustworthy system:

- `keep_trace: true` on mental models caught an empty-scope tag filter that was silently skipping synthesis.
- Reading `last_refreshed_at`, `is_stale`, and `OperationsApi.get_operation_status` lets our Streamlit UI show `PENDING` or `STALE` honestly instead of faking readiness.
- Pairing `reflect` (mental models + directives) with `recall` (raw `document_id`s) powers a real "Why this?" panel.

Repo: https://github.com/polayugender/code_crushers

#AgentMemory #Hindsight #AIAgents #Python

*(First comment after posting: link your live article URL + `https://github.com/vectorize-io/hindsight`)*

---

## 3. Short Video Role Cue (Team Video Contribution)
- **1:00–1:45 Live Demo Part 1:** Show `agent/content-strategist/bank-template.json`, `src/contentmemory/memory.py`, and the **"What I've Learned"** tab demonstrating the 4 Hindsight mental models and background operation status tracking.
