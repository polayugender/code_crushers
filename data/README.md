# FlowDesk ContentMemory Data (`data/`)

**IMPORTANT:** All datasets in this directory are **SYNTHETIC** (`synthetic: true` / `data:synthetic`) and created specifically for FlowDesk (a fictional B2B helpdesk SaaS for small businesses).

## Public Dataset Check (Kaggle & HuggingFace)
Before generating the synthetic FlowDesk history, we searched Kaggle and HuggingFace for an existing B2B SaaS multi-channel dataset:
- **Kaggle:** Checked *LinkedIn Post Engagement Analytics Dataset*, *LinkedIn Post Analytics Data*, and *Open Email Marketing Dataset*. They lack combined B2B SaaS helpdesk copy, named SMB personas, editor rejection feedback, and multi-channel attribution.
- **HuggingFace:** Checked `emailmarketingdataset/B2B-Cold-Email-Benchmark-Dataset-2026`, `emailmarketingdataset/open-email-marketing-dataset`, `marketeam/Marketing-Emails`, and `sanjayram-a/linkedin_posts`. None unify blog + LinkedIn + email performance with editorial review notes.

Accordingly, we built a cohesive 6-month synthetic history (`2026-06-20` to `2026-12-15`) tailored to FlowDesk's brand voice, personas (**Priya** — Support Manager, **Arjun** — Founder), and editorial team.

## Files
- `phase2_sample.json` — Small 5-post + 3-feedback synthetic test fixture used in Phase 2.
- `flowdesk_brand_guide.json` — FlowDesk brand positioning, personas, team members, voice rules, and banned phrases.
- `flowdesk_posts.csv` & `flowdesk_posts.json` — **80 synthetic posts** across `linkedin` (32), `email` (24), and `blog` (24), including email `subject_line` and `open_rate`.
- `flowdesk_editor_feedback.json` — **30 synthetic editor feedback items** (`approved`, `edited`, `rejected` with reasons and actionable rules).
- `flowdesk_decisions_and_comments.json` — 4 campaign decisions and 4 persona comments.

## Embedded Patterns (with Realistic Noise)
1. **LinkedIn format signal:** `how-to` posts (~4.4%–5.9% engagement, 6–12 demos) consistently outperform `announcement` posts (~1.0%–1.8% engagement, 0–2 demos), with realistic outliers (2 noisy how-to dips, 1 noisy announcement lift).
2. **Email subject-line signal:** Short, specific subject lines (<= 45 chars) achieve ~36%–46.5% open rates vs. ~17.5%–25.5% for long/generic subject lines (> 45 chars), with realistic noise (2 August dips, 1 noisy long-subject lift).
3. **Recency & Gap signal:** Recent posts in late Nov–Dec 2026 cover `ticket response time` and `support automation`, creating a clear 30+ day gap for `customer retention` on LinkedIn.
