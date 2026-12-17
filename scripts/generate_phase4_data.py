"""Generate realistic 6-month synthetic content history for FlowDesk (June–December 2026).

All generated data is explicitly labeled synthetic (`synthetic: true`).
"""

from __future__ import annotations

import csv
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"

RNG = random.Random(42)


def _brand_guide() -> dict[str, Any]:
    return {
        "synthetic": True,
        "document_id": "brand-guide-flowdesk-core",
        "company": "FlowDesk",
        "product_summary": (
            "FlowDesk is a lightweight helpdesk SaaS for 5-50 person small businesses: "
            "shared inbox, collision detection, SLA alerts, and practical support automation without enterprise bloat."
        ),
        "audience": "Priya (Support Manager at a 5-20 person support team) and Arjun (Founder at a 10-40 person SaaS/SMB)",
        "personas": [
            {
                "name": "Priya Nair",
                "role": "Support Manager",
                "company_size": "18 employees (6 support reps)",
                "pain_points": [
                    "Monday morning ticket pileups in shared Gmail",
                    "Two agents replying to the same customer",
                    "Missing missing order/account details before first reply",
                    "Robotic chatbots frustrating paying customers",
                ],
                "what_converts": "Step-by-step triage checklists, macro hygiene, honest tool comparisons, 10-min setup walkthroughs",
            },
            {
                "name": "Arjun Mehta",
                "role": "Founder / CEO",
                "company_size": "28 employees",
                "pain_points": [
                    "Silent churn 60 days after slow refund or billing replies",
                    "Support headcount growing faster than revenue",
                    "No visibility into SLA breaches until an angry escalation",
                ],
                "what_converts": "Revenue-retention math, real SMB case studies, cost-of-delay benchmarks, 15-min live demos",
            },
        ],
        "team_members": [
            {"name": "Maya Patel", "role": "Content Marketing Manager"},
            {"name": "Samir Rao", "role": "Head of Marketing (Editor)"},
            {"name": "Elena Brooks", "role": "Customer Success Lead (Reviewer)"},
            {"name": "Rohan Verma", "role": "Product Lead (Reviewer)"},
        ],
        "channels": ["blog", "linkedin", "email"],
        "voice_rules": [
            "Clear, friendly, and practical — write like a peer who has worked a Monday support queue",
            "Lead with concrete operational numbers, real queue friction, or honest trade-offs",
            "Never use vague 'Learn more' CTAs; link demos to the specific workflow shown",
        ],
        "banned_phrases": [
            "game-changer",
            "revolutionary",
            "hyper-competitive landscape",
            "unlock synergies",
            "supercharge your AI journey",
            "next-gen paradigm",
            "thrilled to announce",
        ],
        "primary_goal": "More qualified demo sign-ups",
        "core_topics": [
            "ticket response time",
            "customer retention",
            "support automation",
        ],
        "timestamp": "2026-06-15T09:00:00Z",
    }


LINKEDIN_HOWTOS = [
    ("How a 6-person support team cut first-response time from 4 hours to 28 minutes", "ticket response time", "Priya",
     "We audited 1,200 Monday tickets and found 41% waited on one missing order ID.",
     "3-step triage checklist: pre-submit order ID prompt, 3 auto-tags, and a 15-min morning queue sweep."),
    ("3 shared-inbox rules that stop two reps from answering the same ticket", "ticket response time", "Priya",
     "Nothing burns trust faster than two conflicting replies sent four minutes apart.",
     "Collision alerts, VIP ownership tags, and a clean handoff rule for shift changes."),
    ("The 15-minute Monday backlog sweep every 5-person support team can copy", "ticket response time", "Priya",
     "Monday 9 AM feels chaotic when refunds, bugs, and password resets sit in one bucket.",
     "Three-bucket sorting rule (billing, urgent outage, quick win) that clears 60% of the queue before 10 AM."),
    ("How to catch silent refund churn before renewal day", "customer retention", "Arjun",
     "Slow support rarely causes instant cancellation; it shows up 60 days later at renewal.",
     "Tagging repeat refund tickets, adding a 2-hour SLA alert, and running a 48-hour follow-up check."),
    ("3 macros that actually sound human (and cut handle time by 22%)", "support automation", "Priya",
     "Most canned replies feel robotic because they omit the customer's exact next step.",
     "Before/after rewrite of 3 everyday macros: refund status, bug confirmation, and onboarding check-in."),
    ("How founders can tell when Gmail is silently costing them renewals", "customer retention", "Arjun",
     "At 25 tickets a day, Gmail labels feel free. At 60 tickets a day, things slip quietly.",
     "Three early warning signals: reply collisions, forgotten snoozes, and zero SLA visibility."),
    ("A 3-part escalation checklist so junior reps never guess on billing disputes", "ticket response time", "Priya",
     "Agents stall on hard tickets when escalation thresholds live only in someone's head.",
     "Clear dollar-value and repeat-contact triggers that route billing issues in under 10 minutes."),
    ("2 support automations that save 5 hours a week without annoying customers", "support automation", "Priya",
     "Customers hate bot walls; they love instant order-status lookups and clear routing.",
     "Pairing automatic order lookup with smart VIP escalation instead of forced chatbot deflection."),
    ("How we turned our top 10 recurring tickets into a 1-page self-serve fix", "ticket response time", "Priya",
     "If 140 customers asked the same export question last month, the queue is telling you something.",
     "Weekly tag review + placing the answer directly inside the product tooltip where users stall."),
    ("The 2-hour SLA rule that saved Pine & Co 18% of at-risk SMB accounts", "customer retention", "Arjun",
     "Fast answers matter most on billing and cancellation-intent tickets, not feature questions.",
     "Separating high-risk retention tags from general queue SLAs so founders see risk early."),
    ("How to set realistic response-time targets for a 4-person support team", "ticket response time", "Priya",
     "Copying an enterprise 5-minute SLA burns out a small team in two weeks.",
     "Tiered SLA targets by urgency: 30m billing/outage, 4h workflow block, 1 business day general."),
    ("3 ways to hand off onboarding tickets from CS to support without losing context", "customer retention", "Arjun",
     "New customers hate repeating their setup details to three different people in week one.",
     "Shared account timeline notes, onboarding tag triggers, and a 14-day post-launch pulse check."),
]

LINKEDIN_ANNOUNCEMENTS = [
    ("Introducing FlowDesk Smart Routing 2.0", "support automation", "Arjun",
     "We are thrilled to announce Smart Routing 2.0 is now live for all workspaces!",
     "Overview of five new routing capabilities and a link to our release changelog."),
    ("FlowDesk June Product Roundup: Faster Filters and Dark Mode", "support automation", "Priya",
     "Check out everything our engineering team shipped in June!",
     "Bullet list of 7 UI tweaks, keyboard shortcuts, and filter updates."),
    ("Now Available: FlowDesk Zapier & Webhook Connector Updates", "support automation", "Arjun",
     "Excited to share new webhook triggers for your support stack!",
     "Summary of updated webhook payloads and integration documentation links."),
    ("FlowDesk Summer Release: Custom SLA Badges", "ticket response time", "Priya",
     "Today we're launching customizable SLA status badges across all plans.",
     "Product announcement covering badge colors, admin settings, and workspace toggles."),
    ("We Crossed 1,000 Small Business Teams on FlowDesk!", "customer retention", "Arjun",
     "Grateful to hit 1,000 SMB teams using FlowDesk every day.",
     "Milestone announcement thanking customers and sharing a brief company update."),
    ("New in FlowDesk: Automated Tag Suggestions Beta", "support automation", "Priya",
     "Our new tag suggestion beta is rolling out this week.",
     "Short feature announcement inviting admins to opt into the beta settings panel."),
    ("FlowDesk Autumn Changelog: 6 Workflow Improvements", "support automation", "Arjun",
     "Here's what's new in FlowDesk this October.",
     "Release summary covering bulk merge, export CSV tweaks, and notification preferences."),
    ("Introducing FlowDesk Holiday Coverage Schedules", "ticket response time", "Priya",
     "Holiday coverage schedules are now available in workspace settings.",
     "Feature announcement explaining holiday calendar overrides and out-of-office auto-replies."),
]

LINKEDIN_TEARDOWNS = [
    ("Teardown: Why auto-closing tickets after 24 hours ruins retention", "customer retention", "Arjun",
     "Auto-closing tickets makes your dashboard look green while customers quietly churn.",
     "Data breakdown showing how premature auto-close spikes repeat tickets and hurts renewals."),
    ("Teardown: 4 things we found auditing 900 SMB refund conversations", "customer retention", "Arjun",
     "Refund replies under 2 hours kept 31% of hesitant buyers from cancelling outright.",
     "Real conversation patterns separating empathetic, fast fixes from defensive policy walls."),
    ("Teardown: The hidden cost of forwarding support@ emails to 5 inboxes", "ticket response time", "Priya",
     "Forwarding rules look simple until a VIP reply sits unread in someone's archive.",
     "Side-by-side breakdown of missed SLAs in forwarded Gmail vs. a shared queue."),
    ("Teardown: What happens when you replace a chatbot wall with 3 smart routing rules", "support automation", "Priya",
     "Dropping a rigid bot cut repeat contacts by 29% in three weeks.",
     "Walkthrough of replacing generic bot menus with order-lookup + human handoff."),
    ("Teardown: Why 'Your ticket is important to us' emails lower CSAT", "ticket response time", "Priya",
     "Empty auto-responders train customers to reply twice just to check if anyone read it.",
     "Rewriting auto-acknowledgements to give real queue position and realistic reply windows."),
    ("Teardown: How a 9-person SaaS cut support escalations to engineering in half", "support automation", "Arjun",
     "Engineers were losing 6 hours a week to incomplete bug reports from support.",
     "One 4-field internal bug template inside FlowDesk saved engineering and sped up fixes."),
    ("Teardown: Why weekend ticket spikes hurt Monday retention", "customer retention", "Priya",
     "Customers who wait 52 hours over a weekend start shopping competitors on Monday.",
     "Lightweight Sunday triage rotation + Monday priority tags for small teams."),
    ("Teardown: The 5-line cancellation save reply that worked 28% of the time", "customer retention", "Arjun",
     "Don't beg churned users to stay; ask one specific friction question in plain English.",
     "Exact phrasing + automated 14-day follow-up tag for win-back conversations."),
]

LINKEDIN_OPINIONS = [
    ("Unpopular opinion: Small teams should not aim for zero-touch support", "support automation", "Arjun",
     "Early-stage founders learn more from 20 support tickets than 20 analytics charts.",
     "Why automating away every human conversation blinds product teams to real churn causes."),
    ("Stop measuring support reps only on tickets closed per hour", "ticket response time", "Priya",
     "Speed without resolution just creates a second ticket tomorrow morning.",
     "Why first-contact resolution and repeat-ticket rate belong next to first-response time."),
    ("Your helpdesk shouldn't take 6 weeks and a consultant to configure", "support automation", "Arjun",
     "Enterprise helpdesks were built for 200-agent call centers, not a 12-person SaaS.",
     "Case for lightweight rules, clean defaults, and 15-minute setup."),
    ("Why founders should read 10 support tickets every Friday", "customer retention", "Arjun",
     "Churn surprises happen when leadership only reads summary slide decks.",
     "A simple 20-minute Friday ritual reviewing tagged retention-risk tickets."),
]

SHORT_EMAIL_SUBJECTS = [
    ("28-min first reply", "how-to", "ticket response time", "Priya"),
    ("Fix Monday ticket pileups", "how-to", "ticket response time", "Priya"),
    ("Why refunds cause churn", "case-study", "customer retention", "Arjun"),
    ("Cut 4h off Monday queues", "teardown", "ticket response time", "Priya"),
    ("Stop two-rep reply collisions", "how-to", "ticket response time", "Priya"),
    ("2 automations worth keeping", "teardown", "support automation", "Priya"),
    ("Your Gmail inbox is leaking", "comparison", "ticket response time", "Arjun"),
    ("Save 18% of churned accounts", "case-study", "customer retention", "Arjun"),
    ("3 macros that sound human", "how-to", "support automation", "Priya"),
    ("The 2-hour SLA rule", "case-study", "customer retention", "Arjun"),
    ("When to drop the chatbot", "teardown", "support automation", "Priya"),
    ("15-min Friday ticket audit", "how-to", "customer retention", "Arjun"),
    ("Weekend backlog fix", "teardown", "ticket response time", "Priya"),
    ("Clean bug handoffs to eng", "newsletter", "support automation", "Priya"),
]

LONG_EMAIL_SUBJECTS = [
    ("Introducing Five New Ways FlowDesk Automates Your Entire Support Queue Workflow Today", "announcement", "support automation", "Priya"),
    ("How Growing Small Business Support Teams Can Optimize Multi-Channel Ticket Management", "how-to", "ticket response time", "Priya"),
    ("Everything You Need to Know About Updating Your Customer Support Automation Strategy", "newsletter", "support automation", "Arjun"),
    ("FlowDesk Monthly Product Roundup: New Dashboard Filters, Webhooks, and SLA Reporting", "announcement", "support automation", "Priya"),
    ("Why Modern Small Businesses Are Rethinking Their Legacy Helpdesk Software Architecture", "comparison", "support automation", "Arjun"),
    ("A Comprehensive Guide to Improving Customer Delight Across Every Support Touchpoint", "how-to", "customer retention", "Arjun"),
    ("Learn How Our Latest Shared Inbox Features Help Teams Collaborate More Effectively", "announcement", "ticket response time", "Priya"),
    ("Discover the Best Practices for Scaling Customer Operations Without Losing Quality", "how-to", "customer retention", "Arjun"),
    ("Announcing Our Summer Workflow Improvements and New Integrations for Helpdesk Admins", "announcement", "support automation", "Priya"),
    ("How to Build a Complete Customer Retention Framework From Scratch This Quarter", "case-study", "customer retention", "Arjun"),
]

BLOG_SPECS = [
    ("case-study", "customer retention", "Arjun",
     "Why 34% of churned SMB customers left after a slow refund reply (Pine & Co case study)",
     "Pine & Co added 2-hour SLA alerts on billing tickets and cut quarterly churn by 18%."),
    ("comparison", "ticket response time", "Priya",
     "Shared Gmail inbox vs. lightweight helpdesk: real response times at 1,500 tickets/month",
     "Side-by-side breakdown showing exactly when Gmail breaks and collision alerts pay off."),
    ("how-to", "ticket response time", "Priya",
     "How to cut first-response time under 30 minutes with a 5-person support team",
     "Practical triage workflow covering pre-submit fields, tag routing, and morning sweeps."),
    ("case-study", "support automation", "Arjun",
     "How BrightCart automated 38% of order-status tickets without adding a chatbot wall",
     "Practical lookup automations freed 11 hours/week while lifting CSAT from 86% to 93%."),
    ("comparison", "support automation", "Priya",
     "Rules-based routing vs. full AI deflection: an honest guide for 10-person teams",
     "Where deterministic routing beats open-ended bots, and when NOT to automate replies."),
    ("how-to", "customer retention", "Arjun",
     "How to track repeat-ticket churn in 20 minutes a week",
     "Connecting support tags to renewal health so founders catch silent attrition early."),
    ("teardown", "customer retention", "Arjun",
     "The true cost of a 48-hour support delay on SMB SaaS LTV",
     "Cohort math showing how slow Week-1 onboarding tickets double 90-day churn."),
    ("announcement", "support automation", "Priya",
     "What's new in FlowDesk Smart Routing 2.0 and SLA Reporting",
     "Product update detailing new routing rules, custom badges, and webhook triggers."),
    ("how-to", "support automation", "Priya",
     "7 support macros that speed up replies without sounding copy-pasted",
     "Editable templates with context blanks for billing, bugs, shipping, and onboarding."),
    ("case-study", "ticket response time", "Priya",
     "How Harbor Payroll cleared a 400-ticket Monday backlog in 90 minutes",
     "Team workflow redesign using 3 urgency queues and collision detection."),
    ("comparison", "customer retention", "Arjun",
     "Enterprise helpdesk vs. lightweight SMB helpdesk: 6-month total cost breakdown",
     "Transparent seat, onboarding, and admin overhead comparison for 15-40 person companies."),
    ("teardown", "ticket response time", "Priya",
     "Why your support auto-responder makes customers reply twice",
     "Before/after rewrites that cut duplicate follow-up tickets by 24%."),
    ("announcement", "ticket response time", "Priya",
     "Introducing FlowDesk Holiday Coverage & Shift Handoff Rules",
     "Feature overview for teams managing seasonal spikes without overnight shifts."),
    ("how-to", "customer retention", "Arjun",
     "Building a 14-day post-onboarding check-in loop inside your helpdesk",
     "Simple workflow connecting support history to customer success check-ins."),
    ("case-study", "customer retention", "Arjun",
     "How Northstar Tools saved 22 at-risk accounts by fixing refund handoffs",
     "Eliminating finance-to-support bottlenecks cut refund turnaround from 4 days to 6 hours."),
    ("teardown", "support automation", "Priya",
     "5 support automations that annoy customers (and what to use instead)",
     "Why forced satisfaction popups and 24-hour auto-closes backfire on small teams."),
    ("how-to", "ticket response time", "Priya",
     "Setting SLA tiers that protect your team from burnout during launch weeks",
     "How to prioritize outages and billing over general how-to questions."),
    ("comparison", "support automation", "Arjun",
     "Zendesk vs. FlowDesk for a 20-person SaaS: setup time, rules, and real costs",
     "Honest migration notes from teams that outgrew Gmail but don't want enterprise admin."),
    ("announcement", "support automation", "Arjun",
     "FlowDesk Q3 Release Notes: Faster Search, Bulk Merge, and API Webhooks",
     "Release roundup for workspace admins and operations leads."),
    ("case-study", "support automation", "Priya",
     "How Oakleaf Health cut engineering escalations by 46% with structured bug intake",
     "Required reproduction fields inside FlowDesk saved 7 developer hours per week."),
    ("how-to", "customer retention", "Priya",
     "How to turn angry cancellation tickets into product feedback interviews",
     "Empathetic script and tag workflow for learning from departing customers."),
    ("teardown", "ticket response time", "Priya",
     "Why Monday morning response times double (and 3 fixes that hold all week)",
     "Queue smoothing tactics for teams without weekend shifts."),
    ("comparison", "customer retention", "Arjun",
     "Live chat vs. fast email SLAs for small B2B teams: conversion & retention data",
     "Why promising 2-hour email SLAs beats staffing an under-resourced live chat widget."),
    ("how-to", "support automation", "Priya",
     "Tag hygiene in 10 minutes a week: keeping your helpdesk reports trustworthy",
     "Pruning duplicate tags so monthly retention and automation reports stay accurate."),
]


def _generate_posts() -> list[dict[str, Any]]:
    start = datetime(2026, 6, 20, 14, 0, tzinfo=timezone.utc)
    end = datetime(2026, 12, 15, 16, 0, tzinfo=timezone.utc)
    total_days = (end - start).days  # 178 days

    posts: list[dict[str, Any]] = []

    # Build 32 LinkedIn posts: 12 how-to, 8 announcement, 8 teardown, 4 opinion
    li_pool: list[tuple[str, tuple[str, str, str, str, str]]] = []
    for item in LINKEDIN_HOWTOS:
        li_pool.append(("how-to", item))
    for item in LINKEDIN_ANNOUNCEMENTS:
        li_pool.append(("announcement", item))
    for item in LINKEDIN_TEARDOWNS:
        li_pool.append(("teardown", item))
    for item in LINKEDIN_OPINIONS:
        li_pool.append(("opinion", item))

    # Build 24 Email posts: 14 short subject lines, 10 long subject lines
    email_specs: list[dict[str, Any]] = []
    for subj, fmt, topic, persona in SHORT_EMAIL_SUBJECTS:
        email_specs.append({"subject": subj, "is_short": True, "format": fmt, "topic": topic, "persona": persona})
    for subj, fmt, topic, persona in LONG_EMAIL_SUBJECTS:
        email_specs.append({"subject": subj, "is_short": False, "format": fmt, "topic": topic, "persona": persona})

    # Combine into 80 total slots: 32 LinkedIn + 24 Email + 24 Blog = 80 posts
    # Spread deterministically across the 178-day window, reserving last 25 days for
    # deliberate recent coverage of ticket response time & support automation (avoiding retention on LinkedIn!)
    all_raw: list[dict[str, Any]] = []
    for fmt, (title, topic, persona, hook, summary) in li_pool:
        all_raw.append({
            "channel": "linkedin",
            "format": fmt,
            "topic": topic,
            "persona": persona,
            "title": title,
            "subject_line": "",
            "hook": hook,
            "summary": summary,
        })
    for es in email_specs:
        subj = es["subject"]
        all_raw.append({
            "channel": "email",
            "format": es["format"],
            "topic": es["topic"],
            "persona": es["persona"],
            "title": f"Newsletter: {subj}",
            "subject_line": subj,
            "hook": f"Field notes for {es['persona']}: practical breakdown on {es['topic']}.",
            "summary": f"Email {es['format']} for {es['persona']} covering {es['topic']} with a 15-min FlowDesk demo CTA.",
        })
    for fmt, topic, persona, title, summary in BLOG_SPECS:
        all_raw.append({
            "channel": "blog",
            "format": fmt,
            "topic": topic,
            "persona": persona,
            "title": title,
            "subject_line": "",
            "hook": summary,
            "summary": summary,
        })

    assert len(all_raw) == 80, f"Expected 80 posts, got {len(all_raw)}"

    # Partition posts so recent window (Nov 20 - Dec 15, 2026) reflects recent ticket response time & support automation,
    # while customer retention on LinkedIn was last covered > 35 days ago!
    recent_items: list[dict[str, Any]] = []
    older_items: list[dict[str, Any]] = []
    for item in all_raw:
        is_recent_candidate = (
            item["topic"] in {"ticket response time", "support automation"}
            and len(recent_items) < 10
            and (item["channel"] != "linkedin" or item["format"] in {"how-to", "announcement", "teardown"})
        )
        if is_recent_candidate and (len(recent_items) % 3 == 0 or item["title"].startswith("How a 6-person")):
            recent_items.append(item)
        else:
            older_items.append(item)

    # Ensure exactly 9 recent items in the last 25 days (2026-11-21 to 2026-12-15) and 71 older items (2026-06-20 to 2026-11-19)
    while len(recent_items) > 9:
        older_items.append(recent_items.pop())
    RNG.shuffle(older_items)
    ordered = older_items + recent_items

    for idx, item in enumerate(ordered, start=1):
        if idx <= 71:
            day_offset = int((idx - 1) * (152 / 71)) + RNG.randint(0, 1)
            day_offset = min(day_offset, 152)
        else:
            recent_idx = idx - 72
            day_offset = 154 + int(recent_idx * 24 / 8)
            day_offset = min(day_offset, total_days)

        pub_dt = start + timedelta(days=day_offset, hours=RNG.randint(0, 4))
        pub_str = pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        ch = item["channel"]
        fmt = item["format"]

        open_rate: float | None = None
        notes = ""

        if ch == "linkedin":
            if fmt == "how-to":
                # Pattern: how-to posts beat announcements, with 2 noisy dips
                if idx in (14, 49):
                    impressions = RNG.randint(2400, 3100)
                    eng_rate = round(RNG.uniform(2.0, 2.5), 2)
                    conversions = RNG.randint(2, 3)
                    notes = "Noisy dip: posted late Friday afternoon with less initial discussion."
                else:
                    impressions = RNG.randint(4400, 7900)
                    eng_rate = round(RNG.uniform(4.4, 5.9), 2)
                    conversions = RNG.randint(6, 12)
                    notes = "Strong tactical saves and comments from support managers/founders."
            elif fmt == "announcement":
                # Pattern: announcements underperform, with 1 noisy exception
                if idx == 33:
                    impressions = RNG.randint(3600, 4200)
                    eng_rate = round(RNG.uniform(3.0, 3.4), 2)
                    conversions = RNG.randint(4, 5)
                    notes = "Noisy outlier: customer story embedded inside announcement lifted engagement."
                else:
                    impressions = RNG.randint(1200, 2350)
                    eng_rate = round(RNG.uniform(1.0, 1.8), 2)
                    conversions = RNG.randint(0, 2)
                    notes = "Announcement style drew limited reach and low demo intent."
            elif fmt == "teardown":
                impressions = RNG.randint(3600, 6200)
                eng_rate = round(RNG.uniform(3.4, 4.8), 2)
                conversions = RNG.randint(5, 10)
                notes = "Concrete teardown format drove practical discussion."
            else:  # opinion
                impressions = RNG.randint(2700, 4600)
                eng_rate = round(RNG.uniform(2.6, 3.9), 2)
                conversions = RNG.randint(2, 5)
                notes = "Good comment debate; moderate direct demo clicks."
            clicks = int(impressions * (eng_rate / 100.0) * RNG.uniform(0.75, 1.05))

        elif ch == "email":
            impressions = RNG.randint(2100, 2850)  # delivered recipients
            is_short = len(item["subject_line"]) <= 45
            if is_short:
                # Pattern: short subject lines get higher open rates, with 2 noisy August dips
                if idx in (18, 25):
                    open_rate = round(RNG.uniform(25.0, 28.0), 1)
                    notes = "Noisy summer-lull dip despite short subject line."
                else:
                    open_rate = round(RNG.uniform(36.0, 46.5), 1)
                    notes = f"Short subject line ({len(item['subject_line'])} chars) drove high open rate."
            else:
                # Long subject lines get lower open rates, with 1 noisy exception
                if idx == 41:
                    open_rate = round(RNG.uniform(31.0, 33.5), 1)
                    notes = "Noisy exception: urgency around SLA reporting lifted opens despite 60+ char subject."
                else:
                    open_rate = round(RNG.uniform(17.5, 25.5), 1)
                    notes = f"Long/generic subject line ({len(item['subject_line'])} chars) suppressed opens."
            opens = int(impressions * (open_rate / 100.0))
            clicks = int(opens * RNG.uniform(0.16, 0.29))
            eng_rate = round((clicks / impressions) * 100.0, 2)
            conversions = max(1, int(clicks * RNG.uniform(0.025, 0.055)))

        else:  # blog
            if fmt in {"case-study", "comparison"}:
                impressions = RNG.randint(2900, 5200)
                eng_rate = round(RNG.uniform(3.2, 4.4), 2)
                conversions = RNG.randint(9, 17)
                notes = "High bottom-funnel demo conversion for Arjun/Priya buyers."
            elif fmt == "announcement":
                impressions = RNG.randint(950, 1650)
                eng_rate = round(RNG.uniform(1.2, 2.0), 2)
                conversions = RNG.randint(1, 3)
                notes = "Release note traffic mostly existing users; low net-new demos."
            else:
                impressions = RNG.randint(2100, 3900)
                eng_rate = round(RNG.uniform(2.5, 3.8), 2)
                conversions = RNG.randint(5, 11)
                notes = "Steady organic search and newsletter referral demos."
            clicks = int(impressions * RNG.uniform(0.08, 0.14))

        if conversions >= 9 or (ch == "linkedin" and eng_rate >= 4.4) or (ch == "email" and (open_rate or 0) >= 38.0):
            tier = "top-performer"
        elif conversions <= 2 or (ch == "linkedin" and eng_rate < 2.0) or (ch == "email" and (open_rate or 100) < 25.0):
            tier = "underperformer"
        else:
            tier = "median"

        posts.append(
            {
                "post_id": f"fd-{idx:03d}",
                "synthetic": True,
                "channel": ch,
                "format": fmt,
                "topic": item["topic"],
                "persona": item["persona"],
                "author": "Maya Patel",
                "published_at": pub_str,
                "title": item["title"],
                "subject_line": item["subject_line"],
                "subject_length_chars": len(item["subject_line"]) if item["subject_line"] else None,
                "hook": item["hook"],
                "summary": item["summary"],
                "metrics": {
                    "impressions": impressions,
                    "open_rate": open_rate,
                    "clicks": clicks,
                    "engagement_rate": eng_rate,
                    "conversions": conversions,
                },
                "performance_tier": tier,
                "notes": notes,
            }
        )

    return posts


def _generate_editor_feedback() -> list[dict[str, Any]]:
    raw_feedback = [
        ("rejected", "linkedin", "support automation", "Samir Rao", "2026-06-28T16:15:00Z",
         "Supercharge Your AI Support Journey With FlowDesk",
         "Used banned hype ('supercharge', 'AI journey') and zero concrete workflow details.",
         "Never open with macro hype; start with a concrete queue bottleneck and one measurable fix."),
        ("edited", "email", "ticket response time", "Samir Rao", "2026-07-04T11:30:00Z",
         "Learn How Our Latest Shared Inbox Features Help Teams Collaborate More Effectively",
         "Subject line was 81 characters and read like corporate brochure copy; shortened to 27 chars and led with collision stats.",
         "Keep email subject lines under 42 characters with a single concrete outcome."),
        ("approved", "blog", "customer retention", "Elena Brooks", "2026-07-11T15:00:00Z",
         "Why 34% of churned SMB customers left after a slow refund reply",
         "Approved as drafted: revenue-retention math is grounded and tone stays clear and practical.",
         "For founder-facing retention pieces, connect support response speed directly to renewal math."),
        ("rejected", "linkedin", "ticket response time", "Samir Rao", "2026-07-19T14:20:00Z",
         "In Today's Hyper-Competitive Landscape, Speed Is Everything",
         "Rejected opener for using 'hyper-competitive landscape' cliché without a real support example.",
         "Drop generic macro intros; lead with a specific support queue number or observation."),
        ("edited", "email", "support automation", "Rohan Verma", "2026-07-26T10:45:00Z",
         "FlowDesk Automates Every Ticket Instantly",
         "Overstated product capability; edited to clarify rule-based order lookups vs. human handoff.",
         "Be honest about what automation handles well (status lookups, routing) and where humans step in."),
        ("approved", "linkedin", "ticket response time", "Samir Rao", "2026-08-03T17:00:00Z",
         "How a 6-person support team cut first-response time from 4 hours to 28 minutes",
         "Clean 3-step checklist, zero buzzwords, and concrete pre/post numbers.",
         "Use numbered 3-step checklists with real before/after operational numbers on LinkedIn."),
        ("rejected", "email", "customer retention", "Elena Brooks", "2026-08-09T13:10:00Z",
         "Unlock Synergies Between Support and Customer Success",
         "Rejected for banned phrase 'unlock synergies' and vague 'customer delight' fluff.",
         "Replace buzzwords with exact handoff workflows and retention numbers."),
        ("edited", "blog", "support automation", "Rohan Verma", "2026-08-16T16:40:00Z",
         "Rules-based routing vs. full AI deflection: an honest guide for 10-person teams",
         "Added a 'When NOT to automate' section so Priya-style support managers trust the comparison.",
         "Include honest trade-offs and 'when NOT to buy/automate' caveats in comparison posts."),
        ("approved", "email", "ticket response time", "Samir Rao", "2026-08-22T12:00:00Z",
         "28-min first reply",
         "Short 19-char subject line plus 1-workflow breakdown and a 15-min demo CTA.",
         "Pair sub-35 char subject lines with a single teardown and workflow-specific CTA."),
        ("edited", "linkedin", "support automation", "Samir Rao", "2026-08-30T15:30:00Z",
         "We are thrilled to announce Smart Routing updates!",
         "Cut 'thrilled to announce' and rewrote around the Monday morning misrouted-billing headache.",
         "Even product updates must lead with a customer workflow problem, not 'thrilled to announce'."),
        ("rejected", "blog", "customer retention", "Samir Rao", "2026-09-05T14:00:00Z",
         "The Next-Gen Paradigm of Small Business Helpdesks",
         "Rejected for 'next-gen paradigm' buzzword framing and lack of SMB proof.",
         "Write for 5-50 person teams in plain English; ban 'next-gen' and 'paradigm'."),
        ("edited", "email", "customer retention", "Elena Brooks", "2026-09-12T11:15:00Z",
         "How Better Support Metrics Improve Retention",
         "Changed generic 'Learn More' CTA button to 'See the 2-hour SLA alert in a 15-min demo'.",
         "Never use generic 'Learn More' CTAs; name the exact workflow shown in the demo."),
        ("approved", "linkedin", "customer retention", "Elena Brooks", "2026-09-18T16:05:00Z",
         "Teardown: Why auto-closing tickets after 24 hours ruins retention",
         "Sharp contrarian teardown backed by repeat-ticket friction; friendly, peer-to-peer tone.",
         "Contrarian workflow teardowns work well when grounded in real customer annoyance."),
        ("edited", "linkedin", "ticket response time", "Samir Rao", "2026-09-25T15:45:00Z",
         "5 ways to speed up your queue",
         "Trimmed from 5 generic tips to 3 concrete rules with whitespace for mobile scannability.",
         "Keep LinkedIn posts to 3 tight takeaways with 1-2 line paragraphs."),
        ("rejected", "linkedin", "support automation", "Rohan Verma", "2026-10-01T14:10:00Z",
         "Why FlowDesk Is a Revolutionary Game-Changer for Support",
         "Rejected for 'revolutionary' and 'game-changer' self-praise with zero evidence.",
         "Show the workflow proof instead of praising FlowDesk with adjectives."),
        ("approved", "blog", "ticket response time", "Samir Rao", "2026-10-07T13:20:00Z",
         "Shared Gmail inbox vs. lightweight helpdesk: real response times at 1,500 tickets/month",
         "Strong practical threshold ('30 tickets/day vs 50 tickets/day') that helps Priya self-qualify.",
         "Give concrete volume thresholds so readers immediately recognize their own stage."),
        ("edited", "email", "support automation", "Samir Rao", "2026-10-14T10:30:00Z",
         "Everything You Need to Know About Updating Your Support Automation Strategy",
         "Subject line was 75 chars and vague; replaced with '2 automations worth keeping' (27 chars).",
         "Avoid 'Everything You Need to Know' subject lines; keep them specific and under 40 chars."),
        ("approved", "email", "support automation", "Rohan Verma", "2026-10-21T16:00:00Z",
         "When to drop the chatbot",
         "Punchy 25-char subject line and practical comparison of order-status lookup vs. bot walls.",
         "Focus automation emails on saving customer frustration, not just rep time."),
        ("rejected", "email", "ticket response time", "Samir Rao", "2026-10-27T11:50:00Z",
         "Q4 Helpdesk Architecture Optimization Guide",
         "Rejected for stiff enterprise jargon ('architecture optimization'); off-brand for SMBs.",
         "Write like a helpful teammate, never an enterprise whitepaper."),
        ("edited", "blog", "customer retention", "Elena Brooks", "2026-11-02T15:10:00Z",
         "How to turn angry cancellation tickets into product feedback interviews",
         "Softened opening so it doesn't sound scripted; added exact 3-sentence reply template.",
         "Include copy-pasteable reply templates in practical how-to posts."),
        ("rejected", "linkedin", "customer retention", "Samir Rao", "2026-11-07T17:20:00Z",
         "Delight Customers at Scale With FlowDesk",
         "Rejected for 'delight at scale' cliché and lacking a specific Arjun/Priya pain point.",
         "Name the exact operational pain (refund delay, weekend spike, duplicate reply)."),
        ("edited", "linkedin", "ticket response time", "Samir Rao", "2026-11-11T14:35:00Z",
         "Monday queues are hard — here is our checklist",
         "Rewrote weak opener to lead directly with the 41% missing-order-ID audit stat.",
         "Put the sharpest stat or tension in line 1 before the LinkedIn 'see more' fold."),
        ("approved", "blog", "customer retention", "Elena Brooks", "2026-11-15T12:40:00Z",
         "How Northstar Tools saved 22 at-risk accounts by fixing refund handoffs",
         "Great before/after proof (4 days -> 6 hours) tailored cleanly for Arjun.",
         "Customer stories with concrete turnaround time drops convert founders reliably."),
        ("edited", "email", "ticket response time", "Samir Rao", "2026-11-19T10:15:00Z",
         "A Comprehensive Guide to Improving Customer Response Speed Across Teams",
         "Cut 71-char subject line down to 'Weekend backlog fix' (19 chars) before send.",
         "Short, plain subject lines outperform 'A Comprehensive Guide to...' every time."),
        ("rejected", "linkedin", "support automation", "Samir Rao", "2026-11-24T16:50:00Z",
         "Supercharge Your AI Support Stack Before 2027",
         "Rejected for hype phrasing and zero link to small-team support reality.",
         "Keep all automation advice grounded in 5-50 person team constraints."),
        ("edited", "blog", "support automation", "Rohan Verma", "2026-11-29T15:05:00Z",
         "How Oakleaf Health cut engineering escalations by 46%",
         "Clarified that structured bug forms — not AI magic — caused the 46% drop.",
         "Attribute metric gains accurately to the workflow mechanism, not vague AI claims."),
        ("approved", "linkedin", "ticket response time", "Samir Rao", "2026-12-03T16:30:00Z",
         "The 15-minute Monday backlog sweep every 5-person support team can copy",
         "Approved cleanly: friendly, practical, concrete 3-bucket sweep.",
         "Maintain this exact clear, peer-level tone on operational LinkedIn posts."),
        ("rejected", "email", "support automation", "Elena Brooks", "2026-12-06T11:40:00Z",
         "Announcing Five Exciting New Workflow Capabilities in FlowDesk",
         "Rejected: 63-char announcement subject line and press-release body with no buyer outcome.",
         "Turn product news into a specific workflow teardown with a <= 40 char subject line."),
        ("edited", "linkedin", "ticket response time", "Samir Rao", "2026-12-10T14:55:00Z",
         "Why Monday morning response times double",
         "Moved the link out of the LinkedIn post body and ended with a peer question instead.",
         "Keep external links out of the main LinkedIn body when maximizing organic reach."),
        ("approved", "email", "ticket response time", "Samir Rao", "2026-12-13T09:50:00Z",
         "Clean bug handoffs to eng",
         "25-char subject line, concrete 4-field template, and clear 10-min demo CTA.",
         "Keep newsletters focused on one job, one template, and one workflow demo CTA."),
    ]
    assert len(raw_feedback) == 30
    items: list[dict[str, Any]] = []
    for i, (dec, ch, topic, rev, dt, title, reason, rule) in enumerate(raw_feedback, start=1):
        items.append(
            {
                "feedback_id": f"fb-{i:03d}",
                "synthetic": True,
                "decision": dec,
                "channel": ch,
                "topic": topic,
                "reviewer": rev,
                "reviewed_at": dt,
                "draft_title": title,
                "reason": reason,
                "actionable_rule": rule,
            }
        )
    return items


def _generate_decisions_and_comments() -> dict[str, Any]:
    decisions = [
        {
            "decision_id": "dec-001",
            "synthetic": True,
            "decided_at": "2026-09-01T10:00:00Z",
            "channel": "email",
            "topic": "strategy",
            "title": "Enforce <= 42-char email subject lines after Q3 open-rate drop",
            "rationale": "June-August emails with 55-80 char subjects averaged ~21% opens vs. ~40% for short concrete subjects.",
        },
        {
            "decision_id": "dec-002",
            "synthetic": True,
            "decided_at": "2026-10-02T10:00:00Z",
            "channel": "linkedin",
            "topic": "strategy",
            "title": "Stop standalone feature announcement posts on LinkedIn",
            "rationale": "LinkedIn product announcements averaged <2% engagement; wrap product capabilities inside customer how-to workflows instead.",
        },
        {
            "decision_id": "dec-003",
            "synthetic": True,
            "decided_at": "2026-11-01T10:00:00Z",
            "channel": "blog",
            "topic": "customer retention",
            "title": "Prioritize Arjun (founder) revenue-retention case studies for Q4 demo pipeline",
            "rationale": "Blog case studies connecting SLA speed to churn/LTV generated 12-17 demo sign-ups each.",
        },
        {
            "decision_id": "dec-004",
            "synthetic": True,
            "decided_at": "2026-11-20T10:00:00Z",
            "channel": "all",
            "topic": "ticket response time",
            "title": "Pace ticket-response-time posts to max 1 per 30 days on LinkedIn after Dec sprint",
            "rationale": "Avoid audience fatigue among support managers; pivot late-December calendar to customer retention and practical automation.",
        },
    ]
    comments = [
        {
            "comment_id": "cmt-001",
            "synthetic": True,
            "commented_at": "2026-08-05T15:00:00Z",
            "channel": "linkedin",
            "persona": "Priya",
            "topic": "ticket response time",
            "comment_text": "The pre-submit order ID prompt alone saved our 5-person queue 30 back-and-forth emails this week.",
        },
        {
            "comment_id": "cmt-002",
            "synthetic": True,
            "commented_at": "2026-09-20T14:15:00Z",
            "channel": "linkedin",
            "persona": "Arjun",
            "topic": "customer retention",
            "comment_text": "Auto-closing tickets was our worst CSAT mistake last year. Customers just felt ignored before renewal.",
        },
        {
            "comment_id": "cmt-003",
            "synthetic": True,
            "commented_at": "2026-10-23T11:10:00Z",
            "channel": "email",
            "persona": "Priya",
            "topic": "support automation",
            "comment_text": "Replied to book a demo — we tried a chatbot last quarter and hated it, but automatic order-status lookup makes total sense.",
        },
        {
            "comment_id": "cmt-004",
            "synthetic": True,
            "commented_at": "2026-11-06T16:30:00Z",
            "channel": "blog",
            "persona": "Arjun",
            "topic": "customer retention",
            "comment_text": "The refund-delay churn math convinced our team to finally move off a shared Gmail inbox.",
        },
    ]
    return {"synthetic": True, "decisions": decisions, "comments": comments}


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    brand = _brand_guide()
    posts = _generate_posts()
    feedback = _generate_editor_feedback()
    extra = _generate_decisions_and_comments()

    (DATA_DIR / "flowdesk_brand_guide.json").write_text(json.dumps(brand, indent=2), encoding="utf-8")
    (DATA_DIR / "flowdesk_posts.json").write_text(json.dumps(posts, indent=2), encoding="utf-8")
    (DATA_DIR / "flowdesk_editor_feedback.json").write_text(json.dumps(feedback, indent=2), encoding="utf-8")
    (DATA_DIR / "flowdesk_decisions_and_comments.json").write_text(json.dumps(extra, indent=2), encoding="utf-8")

    csv_path = DATA_DIR / "flowdesk_posts.csv"
    fieldnames = [
        "post_id", "synthetic", "channel", "format", "topic", "persona", "author",
        "published_at", "title", "subject_line", "subject_length_chars", "hook", "summary",
        "impressions", "open_rate", "clicks", "engagement_rate", "conversions",
        "performance_tier", "notes",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for p in posts:
            m = p["metrics"]
            writer.writerow({
                "post_id": p["post_id"],
                "synthetic": p["synthetic"],
                "channel": p["channel"],
                "format": p["format"],
                "topic": p["topic"],
                "persona": p["persona"],
                "author": p["author"],
                "published_at": p["published_at"],
                "title": p["title"],
                "subject_line": p["subject_line"],
                "subject_length_chars": p["subject_length_chars"] if p["subject_length_chars"] is not None else "",
                "hook": p["hook"],
                "summary": p["summary"],
                "impressions": m["impressions"],
                "open_rate": m["open_rate"] if m["open_rate"] is not None else "",
                "clicks": m["clicks"],
                "engagement_rate": m["engagement_rate"],
                "conversions": m["conversions"],
                "performance_tier": p["performance_tier"],
                "notes": p["notes"],
            })

    # Print summary stats & 10 sample rows for review before Hindsight seeding
    li_how = [p for p in posts if p["channel"] == "linkedin" and p["format"] == "how-to"]
    li_ann = [p for p in posts if p["channel"] == "linkedin" and p["format"] == "announcement"]
    em_short = [p for p in posts if p["channel"] == "email" and (p["subject_length_chars"] or 999) <= 45]
    em_long = [p for p in posts if p["channel"] == "email" and (p["subject_length_chars"] or 0) > 45]

    print(f"Generated FlowDesk SYNTHETIC dataset in {DATA_DIR}:")
    print(f"  - Posts: {len(posts)} (LinkedIn={sum(p['channel']=='linkedin' for p in posts)}, "
          f"Email={sum(p['channel']=='email' for p in posts)}, Blog={sum(p['channel']=='blog' for p in posts)})")
    print(f"  - Date span: {posts[0]['published_at'][:10]} to {posts[-1]['published_at'][:10]}")
    print(f"  - LinkedIn how-to avg eng: {sum(p['metrics']['engagement_rate'] for p in li_how)/len(li_how):.2f}% (n={len(li_how)}) "
          f"vs announcement avg eng: {sum(p['metrics']['engagement_rate'] for p in li_ann)/len(li_ann):.2f}% (n={len(li_ann)})")
    print(f"  - Email short subject (<=45 chars) avg open: {sum(p['metrics']['open_rate'] for p in em_short)/len(em_short):.1f}% (n={len(em_short)}) "
          f"vs long subject (>45 chars) avg open: {sum(p['metrics']['open_rate'] for p in em_long)/len(em_long):.1f}% (n={len(em_long)})")
    print(f"  - Editor feedback: {len(feedback)} items | Decisions: {len(extra['decisions'])} | Audience comments: {len(extra['comments'])}")

    print("\n=== 10 Sample Rows (SYNTHETIC) ===")
    sample_indices = [0, 5, 13, 24, 32, 40, 55, 68, 75, 79]
    for idx in sample_indices:
        p = posts[idx]
        m = p["metrics"]
        print(
            f"{p['post_id']} | {p['published_at'][:10]} | {p['channel']:8s} | {p['format']:12s} | "
            f"{p['persona']:6s} | {p['topic']:20s} | imp={m['impressions']} | open={m['open_rate']} | "
            f"eng={m['engagement_rate']}% | demos={m['conversions']} | {p['title'][:55]}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
