# ContentMemory — B2B Content Strategy Agent Powered by Hindsight

**ContentMemory** is an evidence-driven Content Strategy Agent for a small B2B SaaS marketing team (persona: **Maya Patel**, Content Marketing Manager at **FlowDesk**, a fictional helpdesk SaaS for small businesses). It eliminates *content amnesia* by remembering what was published, how it performed, why drafts were approved or rejected, which topics are saturated, and how the brand sounds—getting measurably better with every interaction.

---

## Business Case ($50/Month Value Test)

Small SaaS marketing teams (1–3 people) have no budget for wasted sprints. Without persistent memory, teams repeat topics from two weeks ago, drift into banned buzzwords, and launch product-announcement posts that flop while ignoring formats that convert.

- **Pain solved:** Replaces scattered spreadsheets and forgetful chat threads with one persistent strategy brain across Blog, LinkedIn, and Email.
- **Concrete value:** Avoiding even one off-brand campaign or repeated low-converting sprint saves far more than **$50/month** in team hours and pipeline opportunity—and the self-scoring scorecard holds the agent accountable to real demo sign-ups and engagement medians.

---

## Architecture

```mermaid
flowchart LR
    User["Content Marketing Manager (Streamlit UI)"] -->|"Plan / Draft / Feedback / Results"| Agent["ContentMemoryAgent\n(Groq: openai/gpt-oss-120b)"]
    Agent -->|"Validated Tool Calls + Plain Fallback"| Memory["ContentMemoryStore\n(src/contentmemory/memory.py)"]
    Memory -->|"retain / recall / reflect / mental models"| Hindsight["Hindsight Cloud\n(flowdesk-content-memory)"]
    Agent -->|"Prediction vs Channel Median"| Ledger["PredictionLedger\n(data/predictions_ledger.json)"]
    CSV["CSV Uploads & 6-Mo Synthetic History"] -->|"Row Validation & Dedupe"| Ingestion["ingestion.py"] --> Memory
    Ledger -->|"Evaluated Hits & Misses -> retain_lesson()"| Memory
```

- **Memory Template & Playbooks:** Inspired by [`vectorize-io/self-driving-agents`](https://github.com/vectorize-io/self-driving-agents) (`marketing/content` and `marketing/social-media` agent-as-a-folder pattern), adapted and written from scratch in [`agent/content-strategist/`](agent/content-strategist/).
- **Hindsight Integration Details:** See [`docs/HINDSIGHT.md`](docs/HINDSIGHT.md).
- **Band Desktop Multi-Agent Log:** See [`docs/band.md`](docs/band.md).
- **Demo Video Scripts:** See [`docs/demo_script_60s.md`](docs/demo_script_60s.md) and [`docs/demo_video_script.md`](docs/demo_video_script.md).

---

## Setup & One-Command Live Demo

### 1. Configure Environment
Copy `.env.example` to `.env` and fill in your keys (never commit `.env`):
```powershell
Copy-Item .env.example .env
```
Required variables:
- `HINDSIGHT_API_URL=https://api.hindsight.ai`
- `HINDSIGHT_API_KEY=...`
- `GROQ_API_KEY=...`
- `GROQ_MODEL=openai/gpt-oss-120b`

### 2. Install & Run One-Command Demo (Windows PowerShell)
```powershell
.\run_demo.ps1
```
Or manually:
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### 3. Verify Connectivity & Seed Synthetic Data (Optional Re-seed)
```powershell
.\.venv\Scripts\python.exe scripts\check_hindsight.py
.\.venv\Scripts\python.exe scripts\seed_flowdesk.py
```

---

## Demo Walkthrough (60-Second Flow)

1. **Planner & Drafts (OFF vs ON):** Run `"What should we publish next week on LinkedIn, and why?"` side-by-side to contrast generic LLM advice (**Memory OFF**) against FlowDesk-grounded strategy (**Memory ON**).
2. **"Why this?" Panel:** Expand the recalled Hindsight memories, mental models, and active directives backing each recommendation.
3. **Feedback & Log Results:** Approve/edit/reject drafts with reasons, or log single metrics / CSV uploads (bad rows and duplicates are isolated safely).
4. **Self-Scorecard (Hit / Miss):** Inspect FlowDesk's real computed channel medians (`3.82%` LinkedIn engagement, `37.1%` Email open rate, `10.0` Blog demos), recorded predictions, and honest HIT/MISS outcomes (`scripts/run_phase6.py`).
5. **Learning Curve (1 → 5 → 20):** Compare `"Plan next week's LinkedIn posts to get more demo sign-ups."` across an empty bank, a voice+feedback bank, and the full 6-month bank (`scripts/demo.py`).
6. **What I've Learned:** Inspect the 4 Hindsight mental models (*Brand Voice*, *What Performs*, *Topic Coverage and Gaps*, *Audience Preferences*) and honest background job readiness.

---

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Synthetic Data Notice & Honest Limitations

- **Synthetic Data:** All FlowDesk brand guides, 80 historical posts, 30 editor feedback records, decisions, and comments in `data/` are **synthetic** (`synthetic: true` / `data:synthetic`), designed after checking Kaggle and HuggingFace marketing datasets (see `data/README.md`).
- **Known Limitations:**
  - Groq's on-demand tier enforces an **8,000 TPM** ceiling on `openai/gpt-oss-120b`; rapid back-to-back side-by-side + multi-tool calls may wait briefly on built-in 429 retry backoff.
  - Hindsight observation consolidation and mental model refreshes run asynchronously; newly retained feedback appears immediately in `recall`, while mental models remain marked `stale_needs_refresh` until refreshed.
  - The prediction ledger (`data/predictions_ledger.json`) is stored locally alongside retained `kind:prediction` / `kind:lesson` memories in Hindsight; multi-user team deployments would move the ledger into a shared database.
  - Direct social/CMS publishing (LinkedIn API, HubSpot, WordPress) is intentionally out of scope for this single-workflow hackathon build.
