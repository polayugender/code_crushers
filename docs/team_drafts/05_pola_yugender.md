# Content Drafts — POLA YUGENDER

**Chosen Title (<= 10 words, mentions Hindsight):**  
`I Made My Hindsight Agent Grade Its Own Misses`

---

## 1. Technical Article (Publish on Dev.to / Medium / Hashnode)

# I Made My Hindsight Agent Grade Its Own Misses

Most strategy agents offer advice and walk away. They never check two weeks later whether their recommendation worked, and they certainly never store their own failures in long-term memory. While building **ContentMemory** (https://github.com/polayugender/code_crushers), I wanted our B2B content strategist to keep score on itself—and report misses just as prominently as hits.

## Why Unscored Agents Stay Unaudited

For a small SaaS team (**FlowDesk**), guessing wrong on a week of LinkedIn posts or email sends costs real pipeline. An agent connected to [Hindsight](https://github.com/vectorize-io/hindsight) already remembers past posts and editor feedback, but without a feedback loop comparing *predicted* performance against *actual* results, you never learn where the agent's model of your audience is miscalibrated.

## Anchoring Predictions to Real Channel Medians

In `src/contentmemory/predictions.py`, we never let the LLM invent arbitrary targets. Instead, `compute_channel_medians()` calculates real baselines directly from FlowDesk's post history using `statistics.median`:
- **LinkedIn:** `engagement_rate = 3.82%` (median across 32 posts)
- **Email:** `open_rate = 37.1%` (median across 24 emails)
- **Blog:** `conversions = 10.0` demo sign-ups (median across 24 articles)

```python
for ch, metric_lists in grouped.items():
    ch_meds: dict[str, float] = {}
    for key, vals in metric_lists.items():
        if vals:
            ch_meds[key] = round(float(statistics.median(vals)), 2)
    medians[ch] = ch_meds
```

Those medians are injected into `ContentMemoryAgent` (`src/contentmemory/agent.py`) only when the target bank actually contains retained `kind:post` memories—preventing baseline leakage into cold-start banks. Every planning recommendation emits a structured `prediction-json` block predicting one primary metric against that channel's median, which `_extract_prediction_candidate()` extracts cleanly for the UI.

In Streamlit's **Planner & Drafts** tab (`app.py`), Maya can inspect the predicted target beside the channel median and save it to the scorecard with one click. Later, when she logs real post metrics in **Feedback & Log Results**, selecting that pending prediction triggers evaluation automatically.

## Honest Hit/Miss Grading and Lesson Retention

When real metrics are logged in Streamlit (`app.py`) or via `scripts/run_phase6.py`, `evaluate_prediction()` applies one unambiguous rule—no partial-credit fudging:

```python
actual = round(float(actual_value), 2)
beats_median = actual > record.channel_median if record.channel_median > 0 else True
meets_target = actual >= record.target_value
outcome: Literal["hit", "miss"] = "hit" if (meets_target and beats_median) else "miss"
```

Crucially, both `pred` and the evaluated `lesson` are retained back into [Hindsight](https://hindsight.vectorize.io/) via `ContentMemoryStore.retain_prediction()` and `retain_lesson()` (`src/contentmemory/memory.py`) using deterministic `document_id`s (`prediction-<id>`, `lesson-<id>`) and outcome tags (`outcome:hit` or `outcome:miss`):

```python
return self.retain_text(
    content=content,
    document_id=f"lesson-{_slugify(prediction_id)}",
    context=f"prediction-outcome-{outcome}",
    tags=[
        "kind:lesson",
        f"outcome:{outcome}",
        f"channel:{_slugify(channel)}",
        f"topic:{_slugify(topic)}",
    ],
    timestamp=evaluated_at,
)
```

## Real Example: One Hit and One Miss

Running `scripts/run_phase6.py` against our seeded FlowDesk bank produced a clean contrast:

- **Prediction 1 (`pred-demo-hit-001` — HIT):** Predicted a LinkedIn `how-to` post on `customer retention` for Arjun would beat FlowDesk's `3.82%` median (`target >= 4.39%`). Logged actual result: `5.3%` engagement and `10` demo sign-ups (`fd-live-demo-081`). Marked **HIT**, and Hindsight retained the validation lesson.
- **Prediction 2 (`pred-demo-miss-002` — MISS):** Predicted an Email `teardown` on `support automation` for Priya would beat FlowDesk's `37.1%` open-rate median (`target >= 40.1%`). Logged actual result: `28.1%` open rate (`fd-live-demo-082`) after a 63-character subject line slipped through review. Marked **MISS**, bringing the scorecard to `50.0%` (`1/2`) and retaining the failure lesson into [agent memory](https://vectorize.io/what-is-agent-memory).

When we immediately queried `store.recall("Prediction Outcome Lesson", tags=["kind:lesson"])`, Hindsight returned both `lesson-pred-demo-hit-001` and `lesson-pred-demo-miss-002`—linking the `28.1%` miss back to the long-subject pattern.

## Honest Limitations & Takeaways

One limitation in our current implementation is persistence split: `data/predictions_ledger.json` stores the structured tabular ledger locally for fast Streamlit chart rendering (`compute_scorecard()`), while Hindsight stores the semantic `prediction-*` and `lesson-*` documents. In a multi-user SaaS deployment, that local JSON file should move into Postgres alongside user auth.

Three takeaways any engineer can reuse:
1. **Compute baselines deterministically in code, not in LLM weights.** Let the model reason over real medians.
2. **Never delete or retroactively soften a missed prediction.** Retaining `outcome:miss` memories prevents the agent from repeating the same mistake next month.
3. **Require one falsifiable metric per recommendation.** Vague goals like *"increase awareness"* cannot be evaluated or learned from.

---

## 2. LinkedIn Post (Under 800 Characters)

Most AI strategy agents never have to check if they were right.
They generate a plan, walk away, and repeat the same bad advice next month.

In ContentMemory, we wired a self-scoring loop into Hindsight agent memory:

- Before: recommendations had no target metric or accountability.
- After: every plan predicts one metric against our real channel median (`3.82%` LinkedIn engagement, `37.1%` email open rate).
- When real results arrive, the agent grades itself honestly (`5.3%` LinkedIn HIT, `28.1%` Email MISS when a 63-char subject slipped in) and retains both lessons into Hindsight.

An agent that remembers its misses compounds faster than one that hides them.

Code: https://github.com/polayugender/code_crushers

#AIAgents #Hindsight #AgentMemory #AIMemory

*(First comment after posting: link your live article URL + `https://github.com/vectorize-io/hindsight`)*

---

## 3. Short Video Role Cue (Team Video Contribution)
- **1:45–2:25 Live Demo Part 2:** Walk through the **Self-Scorecard (Hit / Miss)** tab in `app.py` and `src/contentmemory/predictions.py`, highlighting the channel medians, cumulative hit-rate chart, and both the `5.3%` HIT and `28.1%` MISS lessons recalled from Hindsight.
