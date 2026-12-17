# ContentMemory — 3-Minute YouTube Demo Script (Official Content Guide Format)

> **Format:** 1080p screen recording + voiceover (3 minutes). Post publicly on YouTube (not Google Drive).

## 5 High-Performing YouTube Title Options
1. Why Stateless Marketing Agents Keep Failing—And How Hindsight Fixed Ours
2. I Built a Content Strategist With Hindsight That Grades Its Own Misses
3. Memory OFF vs. Hindsight ON: Inside a Self-Improving B2B Agent
4. How Our Marketing Agent Learned Email Open-Rate Rules Without If-Statements
5. Inside ContentMemory: Retain, Recall, Reflect, and Self-Scoring in Python

---

## Thumbnail Prompt (Google Nano Banana — 16:9)
> Generate a viral thumbnail for this YouTube video. Make the thumbnail attention grabbing and something that people scrolling would want to click on if they see it. The aspect ratio needs to be 16:9. Visual concept: split-screen comparison — left side labeled "NO MEMORY" showing a confused red loop of repeated blog topics and "0% Context", right side labeled "HINDSIGHT MEMORY" showing a clean dark-mode dashboard with a glowing brain-graph, "+4.72% vs 1.42%", and an honest "50% Hit/Miss Scorecard" badge. High-contrast clean developer aesthetic, bold readable sans-serif typography, no clutter.

---

## 0:00 – 0:30 | Quick Intro
- **On Screen:** Open VS Code / terminal at `c:\Users\POLA YUGENDER\OneDrive\Desktop\code_crushers` showing `README.md` architecture diagram, then switch to the running Streamlit UI (`.\run_demo.ps1` -> `http://localhost:8501`).
- **Narration:**
  > "Hey everyone, I'm [YOUR NAME] from the Code Crushers team. We built **ContentMemory**—an evidence-driven Content Strategy Agent for B2B marketing teams, built in Python with Hindsight Cloud and Groq (`openai/gpt-oss-120b`). Instead of generating forgetful copy from scratch every week, ContentMemory remembers every post, performance metric, editor rejection, and campaign decision—and keeps an honest scorecard on its own predictions."

## 0:30 – 1:00 | The Problem (Agent Without Memory)
- **On Screen:** In `app.py` (**Planner & Drafts (OFF vs ON)** tab), run `"What should we publish next week on LinkedIn, and why?"` and zoom in on the **left column (`Memory OFF`)**.
- **Narration:**
  > "Here's what happens when a normal LLM runs this workflow with **Memory OFF**. It gives generic SaaS advice—carousels, vague CTAs, invented placeholders—and has zero idea that our product is FlowDesk, that our buyers are support managers like Priya and founders like Arjun, or that we already posted about ticket response times four days ago. That's content amnesia."

## 1:00 – 3:00 | Live Demo (`retain`, `recall`, `reflect`, Mental Models & Scorecard)
- **On Screen (1:00 – 1:45):** Pan to the **right column (`Memory ON`)**, scroll down to **"Why this?"**, expand 2–3 recalled Hindsight memories, and briefly show `agent/content-strategist/bank-template.json` + `src/contentmemory/memory.py`.
- **Narration:**
  > "Now look at **Memory ON**. Under the hood, `bank-template.json` configures Hindsight with 4 directives and 4 mental models—*Brand Voice*, *What Performs*, *Topic Coverage and Gaps*, and *Audience Preferences*. Before recommending anything, `ContentMemoryAgent` in `src/contentmemory/agent.py` calls `recall_content_memory` and `reflect_on_strategy`. It recalls from our 6-month history that LinkedIn `how-to` posts average `4.72%` engagement versus `1.42%` for announcements, flags recent December coverage so we don't repeat ourselves, and shows every underlying memory right here in **Why this?**."
- **On Screen (1:45 – 2:25):** Click **Feedback & Log Results** -> show Approve/Edit/Reject + CSV uploader (`src/contentmemory/ingestion.py`), then click **Self-Scorecard (Hit / Miss)** (`src/contentmemory/predictions.py`).
- **Narration:**
  > "When an editor rejects hype copy or logs metrics via CSV, `retain_editor_feedback` and `retain_published_post` persist it with deterministic `document_id`s and ISO timestamps. And here's our favorite part—the **Self-Scorecard**. Every recommendation predicts one metric against FlowDesk's real channel median (`3.82%` LinkedIn engagement, `37.1%` Email open rate). When we log real results, ContentMemory marks itself **HIT** (`5.3%` LinkedIn) or **MISS** (`28.1%` Email when a 63-char subject line slipped through) and retains both lessons into Hindsight."
- **On Screen (2:25 – 3:00):** Click **Learning Curve (1 → 5 → 20)** (`scripts/demo.py` / `data/learning_curve_run.json`) and **What I've Learned**.
- **Narration:**
  > "Finally, in **Learning Curve**, you can see the exact same prompt across three live Hindsight banks: Interaction 1 (empty bank baseline), Interaction 5 (brand voice and editor feedback), and Interaction 20 (full 6-month history, `224` recalled memories, and past decisions). And in **What I've Learned**, we track Hindsight's background operation status honestly so the UI never claims something is learned before consolidation finishes."

## 3:00 – 3:30 | Key Takeaway & What Surprised Us
- **On Screen:** Show `src/contentmemory/memory.py` (`ensure_bank` mental-model tag sync) and the GitHub repo `https://github.com/polayugender/code_crushers`.
- **Narration:**
  > "What surprised us most? When we first configured Hindsight mental models, adding multiple `tags` filtered out memories until `keep_trace: true` showed us why zero sources were in scope—clearing that scope unlocked 5,000-character syntheses across all 4 models. Check out the full code on GitHub, and thanks for watching!"
