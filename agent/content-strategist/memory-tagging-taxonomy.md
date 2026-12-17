# Memory Tagging & Document ID Taxonomy

Consistent tags and stable document IDs make Hindsight `recall`, `reflect`, and idempotent seeding reliable.

## Stable Document ID Conventions
Every retained item should use a deterministic `document_id` so re-running imports or uploads updates cleanly instead of duplicating memories:
- Brand guide / voice doc: `brand-guide-<section-slug>`
- Persona profile: `persona-<persona-slug>`
- Published post: `post-<channel>-<YYYY-MM-DD>-<slug>`
- Performance snapshot: `perf-<post-document-id>` or `perf-<channel>-<YYYY-MM-DD>-<slug>`
- Editor feedback: `feedback-<YYYY-MM-DD>-<slug>`
- Audience comment / reply: `comment-<channel>-<YYYY-MM-DD>-<slug>`
- Campaign decision: `decision-<YYYY-MM-DD>-<slug>`
- Prediction record: `prediction-<YYYY-MM-DD>-<id>`
- Prediction outcome / lesson: `lesson-<prediction-id>`

## Standard Tags
Use lowercase `namespace:value` tags on `retain()` calls:
- **Channel:** `channel:blog`, `channel:linkedin`, `channel:email`
- **Format:** `format:how-to`, `format:case-study`, `format:announcement`, `format:comparison`, `format:teardown`, `format:opinion`, `format:checklist`, `format:newsletter`
- **Topic:** `topic:<slug>` (e.g., `topic:onboarding-drop-off`, `topic:attribution`, `topic:pricing-page`, `topic:soc2-compliance`)
- **Persona:** `persona:<slug>` (e.g., `persona:revops-lead`, `persona:vp-marketing`, `persona:founder-cto`)
- **Memory Kind:** `kind:brand-voice`, `kind:post`, `kind:performance`, `kind:feedback`, `kind:decision`, `kind:comment`, `kind:prediction`, `kind:lesson`
- **Feedback Outcome:** `feedback:approved`, `feedback:edited`, `feedback:rejected`
- **Performance Tier:** `tier:top-performer`, `tier:median`, `tier:underperformer`

## Context & Timestamp Rules
- Always pass the real event or publish date as `timestamp` (ISO-8601) so Hindsight's temporal retrieval accurately distinguishes "last 30 days" from "5 months ago".
- Use `context` to describe the source event (e.g., `"published-linkedin-post"`, `"editor-review-rejection"`, `"monthly-campaign-retro"`).
