# Content Drafts — MEDISETTY DHEERAJ

**Chosen Title (<= 10 words, mentions Hindsight):**  
`Why I Put Memory OFF Next to Hindsight ON`

---

## 1. Technical Article (Publish on Dev.to / Medium / Hashnode)

# Why I Put Memory OFF Next to Hindsight ON

If memory works silently inside an agent, users assume it is just another chat wrapper—and worse, engineers cannot tell whether retrieved context actually improved the output. When designing the interface for **ContentMemory** (https://github.com/polayugender/code_crushers), we built every screen around making [Hindsight](https://github.com/vectorize-io/hindsight) memory visible, inspectable, and falsifiable.

## Designing Around One Persona Instead of Generic Chat

Our user is Maya Patel, a content marketing manager on a small SaaS team (**FlowDesk**). She does not want an open-ended prompt playground; she wants to know what to publish next week, why it beats alternatives, and where her feedback went.

So `app.py` organizes the workflow into focused tabs rather than a single chat thread:
1. **Planner & Drafts (OFF vs ON):** Runs the exact same query against `memory_enabled=False` and `memory_enabled=True` side-by-side.
2. **"Why this?" Panel:** Expands the actual `RecalledMemory` records (`memory_type`, `document_id`, `occurred_start`, `tags`) and active directives behind the Memory ON answer.
3. **Feedback & Log Results:** Captures `approved` / `edited` / `rejected` editorial notes and CSV/single-post metrics.
4. **Self-Scorecard (Hit / Miss):** Tracks computed channel medians and cumulative hit rate over time.
5. **Learning Curve (1 → 5 → 20):** Contrasts the same prompt across three real Hindsight memory banks.
6. **What I've Learned:** Exposes Hindsight's 4 mental models with honest async readiness badges.

## Making the Delta Obvious in `_render_planner_tab`

Putting **Memory OFF** and **Memory ON** in adjacent `st.columns(2)` immediately exposes whether [agent memory](https://vectorize.io/what-is-agent-memory) is carrying real weight:

```python
if compare_mode.startswith("Side-by-side"):
    with st.spinner("Running Memory OFF (generic baseline)..."):
        st.session_state.off_response = agent.run(query.strip(), memory_enabled=False)

with st.spinner("Running Memory ON (recalling FlowDesk history & reflecting)..."):
    st.session_state.on_response = agent.run(query.strip(), memory_enabled=True)
```

On `"What should we publish next week on LinkedIn, and why?"`:
- **Memory OFF** writes generic SaaS templates with placeholder `[X%]` claims and no awareness of FlowDesk's audience.
- **Memory ON** cites FlowDesk's `4.72%` LinkedIn `how-to` engagement vs. `1.42%` announcements, flags the December 15 `ticket response time` post so we do not repeat it, and tailors the hook to **Priya** (Support Manager) or **Arjun** (Founder).

Right underneath, `_render_why_this_panel()` shows the exact `RecalledMemory` items so Maya never has to trust a black box:

```python
for idx, mem in enumerate(res.recalled_memories[:10], start=1):
    date_label = mem.occurred_start[:10] if mem.occurred_start else "n/a"
    doc_label = mem.document_id or "consolidated-observation"
    header = f"{idx}. [{mem.memory_type}] {doc_label} ({date_label})"
    with st.expander(header, expanded=(idx <= 3)):
        st.write(mem.text)
```

## Proving Compounding Learning Across Three Real Banks

A static side-by-side only proves memory helps once. To prove the agent *keeps* getting smarter, `scripts/demo.py` provisions three separate Hindsight banks and runs `"Plan next week's LinkedIn posts to get more demo sign-ups."` against all three:
- **Interaction 1 (`flowdesk-demo-stage1`, 0 memories):** `empty_bank_baseline`, generic advice.
- **Interaction 5 (`flowdesk-demo-stage5`, 13 recalled memories):** Brand guide + 4 editor reviews—adopts FlowDesk's peer tone, names Priya and Arjun, drops banned buzzwords.
- **Interaction 20 (`flowdesk-content-memory`, 224 recalled memories + 4 mental models):** Cites `fd-078` and `fd-080` (9 demos each), approved feedback `fb-027`, and 30-day repeat checks.

Inside `_render_learning_curve_tab()` (`app.py`), presenters can load the saved real run from `data/learning_curve_run.json` or trigger a fresh live 3-bank pass directly from the browser:

```python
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
```

We also hit a subtle cross-bank leak while testing Interaction 5: our helper `_format_medians_context()` originally read `data/flowdesk_posts.json` whenever `empty_bank=False`, leaking FlowDesk's `3.82%` median into Stage 5 even though Stage 5 had zero posts. Gating median injection on actual `kind:post` recall fixed that cleanly (`scripts/demo.py` verified `[above median]` in Stage 5).

## One Honest Tradeoff & Takeaways

Running **Memory OFF + Memory ON** sequentially in Streamlit against Groq's 8,000 TPM tier adds a few seconds of latency when rate-limit backoff kicks in. Providing a `"Memory ON only"` radio option next to `"Side-by-side"` lets daily users skip the redundant baseline call once they already trust the system.

For more details on Hindsight's APIs and multi-strategy retrieval, check the [Hindsight docs](https://hindsight.vectorize.io/).

---

## 2. LinkedIn Post (Under 800 Characters)

An AI agent UI that hides its memory looks indistinguishable from a generic chat wrapper.

When designing ContentMemory in Streamlit on top of Hindsight agent memory, we built every screen to make learning inspectable:

- Side-by-side Memory OFF vs Memory ON on the main planner screen.
- A "Why this?" panel showing the exact `document_id`s, dates, and tags behind every pick.
- A 1 -> 5 -> 20 Learning Curve tab running the same prompt live across 3 real Hindsight banks (0 -> 13 -> 224 recalled memories).
- Honest `READY` / `STALE` / `PENDING` mental-model badges synced to background jobs.

Repo: https://github.com/polayugender/code_crushers

#AIAgents #Hindsight #AgentMemory #LLM

*(First comment after posting: link your live article URL + `https://github.com/vectorize-io/hindsight`)*

---

## 3. Short Video Role Cue (Team Video Contribution)
- **2:25–3:30 Live Demo Part 3 & Wrap-up:** Walk through **Planner OFF vs ON**, **"Why this?"**, and **Learning Curve (1 → 5 → 20)** in `app.py`, and close with what surprised the team (`keep_trace: true` mental-model scope fix + repo URL).
