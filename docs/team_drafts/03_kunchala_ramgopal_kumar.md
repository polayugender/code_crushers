# Content Drafts — KUNCHALA RAMGOPAL KUMAR

**Chosen Title (<= 10 words, mentions Hindsight):**  
`Debugging Tool Failures in Groq With Hindsight Fallbacks`

---

## 1. Technical Article (Publish on Dev.to / Medium / Hashnode)

# Debugging Tool Failures in Groq With Hindsight Fallbacks

Tool-calling demos almost always assume three things that break in production: the LLM emits valid JSON matching your schema, your rate-limit budget never runs dry mid-loop, and your external memory API is always reachable. Building **ContentMemory** (https://github.com/polayugender/code_crushers) with Groq (`openai/gpt-oss-120b`) and [Hindsight](https://github.com/vectorize-io/hindsight) forced us to engineer around all three failures on day one.

## Where ContentMemory Sits

`ContentMemoryAgent` (`src/contentmemory/agent.py`) exposes three Hindsight-backed tools to `openai/gpt-oss-120b`:
- `recall_content_memory(query, channel, kind, budget)`
- `reflect_on_strategy(query, budget)`
- `get_mental_models()`

When everything works, the model calls Hindsight tools, inspects returned facts and mental models, and writes a grounded weekly content plan or post draft. When anything breaks—bad tool arguments, Groq `BadRequestError`, 429 rate limits, empty banks, or an unreachable Hindsight server—the agent degrades cleanly instead of crashing or inventing numbers.

## Strict Pydantic Validation + Bounded Plain Fallback

Every tool call passes through `json.loads` and a Pydantic `BaseModel` with `extra="forbid"`. For example:

```python
class RecallToolArgs(BaseModel):
    """Validated arguments for `recall_content_memory`."""

    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=3, max_length=500)
    channel: Literal["blog", "linkedin", "email"] | None = None
    kind: Literal["post", "performance", "feedback", "brand-voice", "decision", "comment", "lesson"] | None = None
    budget: Literal["low", "mid", "high"] = "mid"
```

If an argument fails validation or JSON parsing fails, `_execute_tool()` returns the exact error payload as a `role="tool"` message and increments `tool_errors`. Up to `max_tool_errors=2`, the model can self-correct. On the third failure—or immediately if Groq raises `groq.BadRequestError` (`tool_use_failed`)—the agent abandons tool calling and runs `_run_plain_fallback()`:

```python
if tool_errors > self.max_tool_errors:
    reason = f"Exceeded max_tool_errors ({self.max_tool_errors}); falling back to plain non-tool flow."
    warnings.append(reason)
    return self._run_plain_fallback(
        user_query,
        memory_enabled=True,
        reason=reason,
        ...
    )
```

Crucially, `_run_plain_fallback` does **not** fall back to an ungrounded generic LLM. It invokes `store.recall(...)` and `store.reflect(...)` directly from Python, injects the retrieved memories into a plain non-tool Groq completion (no `tools=` parameter), and marks `fallback_triggered=True` so the UI shows what happened transparently.

## Surviving an 8,000 TPM Limit on `openai/gpt-oss-120b`

We hit a real surprise during multi-turn testing: Groq's on-demand tier enforces an **8,000 tokens-per-minute (TPM)** limit on `openai/gpt-oss-120b`. When `get_mental_models()` returned four full 5,000-character syntheses plus 12 recalled memories in one loop, the *very next* user request failed with `429 rate_limit_exceeded: Please try again in 9.09s`.

Two changes fixed it:
1. **Payload trimming:** We capped `recall_content_memory` tool responses to 8 items (`text[:350]`) and mental model content in tool outputs to 1,000 characters.
2. **Message-aware backoff:** In `_call_groq_with_retry()`, we check both `Retry-After` headers and Groq's `"try again in X.XXs"` error text so the retry waits just past the exact cooldown window instead of retrying too early:

```python
if retry_after is None:
    match = re.search(r"try again in\s+([0-9]+(?:\.[0-9]+)?)s", str(exc), re.IGNORECASE)
    if match:
        retry_after = float(match.group(1)) + 0.75
delay = min(retry_after if retry_after is not None else (2.0 * (2**attempt)), 20.0)
time.sleep(delay)
```

## Empty Banks, Filtered Zeroes, and Unreachable Hindsight

Testing across three bank stages revealed another subtle edge case: on a bank that only had brand guidelines and editor feedback (no published posts yet), the model called `recall_content_memory(kind="post")`, got `0` results, and mistakenly concluded the bank was completely empty. Updating our system prompt to retry unfiltered when a filtered recall returns zero fixed that immediately—giving the agent access to all 13 brand-voice memories.

For complete outages, `_check_bank_state()` catches `MemoryServiceError` from [Hindsight](https://hindsight.vectorize.io/) and transitions to `hindsight_unreachable_fallback`, instructing the LLM to state plainly that historical [agent memory](https://vectorize.io/what-is-agent-memory) is offline and forbidding invented metrics. All of these paths are covered in `tests/test_agent_errors.py`.

## Concrete Error-Handling Verification

In `scripts/run_phase3.py`, we wrapped a real Groq client with `FaultInjectingGroqClient` that forced three consecutive bad tool calls (`unexpected_field`, `query="x"`, and `{malformed json`). Pydantic caught all three, exceeded `max_tool_errors=2`, triggered `mode=memory_plain_fallback`, pulled 74 memories directly from Hindsight, and still returned a grounded recommendation.

We also guarded the configuration boundary before any network call runs. Because `qwen/qwen3-32b` was retired on July 17, 2026, `ContentMemoryAgent.__init__()` rejects retired model IDs up front rather than failing mid-request:

```python
RETIRED_MODELS = {"qwen/qwen3-32b"}

if settings.groq_model in RETIRED_MODELS:
    raise AgentConfigurationError(
        f"Configured GROQ_MODEL '{settings.groq_model}' is retired. Use 'openai/gpt-oss-120b'."
    )
```

That combination—config validation, strict Pydantic tool argument parsing (`extra="forbid"`), bounded retries with cooldown parsing, and a Python-grounded plain fallback—means every failure mode in `ContentMemoryAgent` is deterministic and testable in CI without live API keys (`tests/test_agent_errors.py`).

## Lessons Learned

1. **Always build a non-tool fallback that still calls your memory layer.** Losing tool calling shouldn't mean losing memory.
2. **Trim tool return payloads aggressively.** Returning 20KB of mental-model markdown inside a tool message burns TPM quotas fast.
3. **Parse provider cooldown hints from 429 bodies.** Blind exponential backoff wastes retries if the API tells you `"try again in 9.09s"`.
4. **Tell tool-calling models how to recover from 0-result filtered queries.** Filtered `recall(..., kind="post")` returning `[]` does not mean the bank is empty.

---

## 2. LinkedIn Post (Under 800 Characters)

Tool-calling demos work until the LLM emits `{malformed json`, hits an 8,000 TPM limit, or loses connection to memory.

While building ContentMemory with Groq (`openai/gpt-oss-120b`) and Hindsight agent memory, we hardened every failure path:

- Strict Pydantic schemas (`extra="forbid"`) catch bad tool args and return actionable errors to the model.
- After 2 tool failures (or Groq `BadRequestError`), the agent drops into a plain non-tool flow that still calls Hindsight `recall` + `reflect` in Python.
- Trimming tool payloads + parsing Groq's `"try again in X.XXs"` eliminated 429 crashes.
- Empty banks and offline Hindsight degrade honestly without inventing fake metrics.

Code & tests: https://github.com/polayugender/code_crushers

#AIAgents #Groq #Hindsight #Python

*(First comment after posting: link your live article URL + `https://github.com/vectorize-io/hindsight`)*

---

## 3. Short Video Role Cue (Team Video Contribution)
- **Resilience Demo Insert:** Briefly show `src/contentmemory/agent.py` (`RecallToolArgs` + `_run_plain_fallback`) and `python -m unittest discover -s tests -v` passing all 20 resilience, memory, CSV, and prediction tests.
