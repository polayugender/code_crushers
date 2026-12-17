# Content Drafts — VEENAVANKA SAI SIDHARTHA

**Chosen Title (<= 10 words, mentions Hindsight):**  
`Why I Replaced Stateless Content Prompts With Hindsight`

---

## 1. Technical Article (Publish on Dev.to / Medium / Hashnode)

# Why I Replaced Stateless Content Prompts With Hindsight

Every content pipeline I have seen built on raw LLM calls fails the exact same way in week three: it repeats last Tuesday's topic, forgets why an editor rejected a draft on Friday, and reverts to generic marketing prose. You do not fix that with a longer system prompt; you fix it by giving the agent persistent, structured memory.

When we built **ContentMemory** (https://github.com/polayugender/code_crushers), our goal was simple: design a strategy agent for a B2B SaaS marketing team (**FlowDesk**, a helpdesk SaaS for 5–50 person teams) that improves measurably from interaction 1 to interaction 20. Instead of bolting a naive vector store onto a chat loop, we built the memory layer directly on [Hindsight](https://github.com/vectorize-io/hindsight) using [agent memory](https://vectorize.io/what-is-agent-memory) primitives: `retain`, `recall`, `reflect`, mental models, and directives.

## What the System Does and How It Hangs Together

ContentMemory separates **reasoning** from **memory**. Groq (`openai/gpt-oss-120b`) handles tool orchestration, planning, and copy drafting inside `src/contentmemory/agent.py`, while Hindsight Cloud manages fact extraction, temporal indexing, entity graphs, observation consolidation, and long-horizon synthesis via `src/contentmemory/memory.py`.

A single brand bank (`flowdesk-content-memory`) is provisioned declaratively from `agent/content-strategist/bank-template.json`. From day one, every interaction flows through one loop:

1. **Before planning or drafting:** the agent calls `recall_content_memory` and `reflect_on_strategy` to pull past posts, metrics, editor feedback, and active directives.
2. **During recommendation:** the agent anchors one primary metric against computed channel medians (`3.82%` LinkedIn engagement, `37.1%` email open rate, `10.0` blog demo sign-ups).
3. **After review or publishing:** editor decisions (`approved`, `edited`, `rejected` + rationale) and real metrics are retained back into Hindsight with deterministic `document_id`s and ISO-8601 timestamps.

## Why Flat Vector Search Breaks on Marketing History

Standard chunk-based RAG treats every document as flat text. Ask a plain vector index *"What should we post on LinkedIn next week?"* and it happily retrieves a rejected draft alongside a top-performing case study—or misses that you covered the exact same topic four days ago because vector similarity ignores calendar decay.

We modeled each memory kind explicitly in `ContentMemoryStore` (`src/contentmemory/memory.py`) with `namespace:value` tags and deterministic `document_id`s. Here is how our template (`agent/content-strategist/bank-template.json`) configures Hindsight's extraction and behavioral profile:

```json
{
  "version": "1",
  "bank": {
    "reflect_mission": "You are ContentMemory, an evidence-driven B2B SaaS Content Strategy Agent serving a lean marketing team. Ground every recommendation, topic plan, prediction, and draft in retained brand guidelines, historical post performance, editor feedback...",
    "retain_extraction_mode": "custom",
    "disposition_skepticism": 4,
    "disposition_literalism": 4,
    "disposition_empathy": 3,
    "enable_observations": true
  }
}
```

Setting `disposition_skepticism=4` and `disposition_literalism=4` matters more than people expect. Lower skepticism lets a synthesis gloss over missing sample sizes; high skepticism plus our `never-invent-metrics` directive forces the agent to cite exact post IDs or admit when a bank is empty.

## Code-Backed Look at Retaining Structured Marketing Events

In `src/contentmemory/memory.py`, every post and performance snapshot goes through `build_post_item()` so re-seeding or CSV re-uploads stay idempotent and preserve real publish dates:

```python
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
    },
}
```

Similarly, when an editor rejects a draft in Streamlit (`app.py`), `retain_editor_feedback()` stores not just `"rejected"`, but the excerpt, reviewer (`Samir Rao` or `Elena Brooks`), reason, and actionable rule under `feedback-<id>` with `feedback:rejected`.

To prevent silent hallucinations when the bank has no history yet, `ContentMemoryAgent.run()` (`src/contentmemory/agent.py`) checks the bank state before entering its tool loop:

```python
empty_bank, memory_unavailable, bank_warning = self._check_bank_state()
if empty_bank or memory_unavailable:
    return self._run_plain_fallback(
        user_query,
        memory_enabled=True,
        reason=bank_warning or "bank_unavailable",
        ...
        empty_bank=empty_bank,
        memory_unavailable=memory_unavailable,
    )
```

## Before vs. After: Watching the Same Prompt Evolve

To verify that memory actually changes decisions rather than adding decorative citations, we ran the exact same prompt—`"Plan next week's LinkedIn posts to get more demo sign-ups."`—against three real Hindsight banks via `scripts/demo.py`:

- **Interaction 1 (`flowdesk-demo-stage1`, `0` memories):** `mode=empty_bank_baseline`. The agent states plainly that the bank is empty and produces generic SaaS advice (`"How [Company A] cut onboarding time by 40%"`, generic carousel/video tips).
- **Interaction 5 (`flowdesk-demo-stage5`, `13` recalled memories):** Brand guidelines + 4 editor feedback items are present, with zero post metrics yet. The agent immediately switches to FlowDesk's named personas (**Priya**, Support Manager; **Arjun**, Founder), adopts a peer-level practical tone, drops banned buzzwords (`"game-changer"`, `"hyper-competitive landscape"`), and keeps metric targets uninvented (`[above median]`).
- **Interaction 20 (`flowdesk-content-memory`, `224` recalled memories + 4 mental models):** Now backed by 6 months of multi-channel history, the agent cites exact top-performing posts (`fd-078` and `fd-080`, 9 demo sign-ups each), references approved feedback `fb-027`, checks 30-day recency against the December 15 `ticket response time` post, and targets gaps for Priya and Arjun anchored to FlowDesk's `3.82%` LinkedIn engagement median.

You can inspect the full [Hindsight documentation](https://hindsight.vectorize.io/) for how `recall` combines semantic, keyword, graph, and temporal signals under the hood to make that 30-day recency check work without custom SQL filters.

## Lessons Learned

1. **Directives beat prompt repetition.** Encoding `no-unflagged-recent-repeats` and `never-invent-metrics` as Hindsight directives in `bank-template.json` kept `reflect` consistent across every query without bloating every user prompt.
2. **Empty-bank and unreachable-memory paths need first-class code.** If your agent assumes memories always exist, the first cold-start run will hallucinate fake company metrics to satisfy the user.
3. **Mental model scopes fail silently unless you inspect traces.** Early on, putting multiple `kind:*` tags on our mental models filtered out all documents because no single document carried every tag. Enabling `keep_trace: true` caught it immediately.
4. **Honest background state matters in UIs.** Observation consolidation and mental model refreshes run asynchronously; our UI never marks a model `ready` while `is_stale` is true or `content` is empty.

---

## 2. LinkedIn Post (Under 800 Characters)

Most AI marketing agents have the memory of a goldfish.
They write 500 words in 3 seconds, repeat last week’s topic, and forget why your editor rejected Friday’s draft.

We built ContentMemory on Hindsight agent memory + Groq (`openai/gpt-oss-120b`) to fix content amnesia:

- Before: generic LinkedIn carousels, invented placeholders, zero awareness of past flops.
- After: recalls 6 months of posts & editor rejections, flags <30-day repeats, and cites exact winners (`4.72%` how-to vs `1.42%` announcements).
- Every recommendation logs a prediction against our real channel median—and grades misses honestly (`28.1%` email open miss retained as a permanent lesson).

Code & architecture: https://github.com/polayugender/code_crushers

#AIAgents #Hindsight #AgentMemory #LLM

*(First comment after posting: link your live article URL + `https://github.com/vectorize-io/hindsight`)*

---

## 3. Short Video Role Cue (Team Video Contribution)
- **0:00–0:30 Intro & Vision:** Present the opening 30 seconds of `docs/demo_video_script.md`—introduce ContentMemory, why stateless content prompts fail after week two, and show the `Memory OFF` vs `Memory ON` split in `app.py`.
