# Syncfloww: personal publishing launch

Owner: Frank Jane Partner. Updated 26 November 2026.

## Outcome and dates

Make Frank Jane Partner's channels consistently useful: document real technical work,
share lessons, start conversations, and build a community. Avoid invented achievements,
spam, automatic follows, fake engagement, or meaningless commits to manufacture activity.
December 1 is the early usable target; December 31 is the completion target for January 2027.
This interprets the request's conflicting December/January phrasing without blocking work.
The dates are milestones, not promises of third-party approval.

## Delivery sequence and acceptance checklist

Checked means implemented, not proven with real provider credentials.

### Foundation: daily planning and content
- [x] Brand-scoped editorial calendar with local-time daily slots and content pillars.
- [x] Plan 1–31 days, one slot per platform/day; repeat planning does not duplicate existing slots.
- [x] Facebook, Instagram, TikTok, LinkedIn, Reddit, X, YouTube, Threads, Bluesky editorial support.
- [x] Saved brief, platform-specific AI draft, manual editing, approval and revision conflict detection.
- [x] Moving or editing a draft clears approval. AI cannot overwrite a newer human edit.
- [x] Month view grouped by date, platform filter, browser-time rescheduling, ICS calendar export.
- [x] Record manually published posts with platform-specific HTTPS URLs; clearly label self-reporting.
- [x] Preserve manual planning when an AI provider fails or quota runs out.
- [ ] Connect approved scripts/ideas directly to calendar slots without copy/paste.
- [ ] Bulk generation with a durable queue, progress, per-item costs and cancellation.
- [ ] Link calendar entries to provider publication receipts automatically.
- [ ] Weekly objectives, completion trends, actual follower/engagement analytics and review notes.
- [ ] Media library, asset uploads, subtitles and video production workflow.

### Publishing integrations
- [x] Existing Facebook Page publishing, reviewed comments and reviewed Messenger inbox.
- [x] Existing optional Instagram linked-business image publishing.
- [x] Existing TikTok creator OAuth, verified-media video publishing and status polling.
- [x] LinkedIn member OAuth, encrypted token storage, token expiry handling, text publishing,
      explicit visibility, durable scheduling, cancellation, receipts and uncertainty handling.
- [x] Optional GitHub scheduled worker every 15 minutes, up to five actions per invocation.
- [ ] User enables official products/scopes, confirms accounts, and completes live acceptance.
- [ ] Facebook app verification/review/documentation remains an owner/platform dependency.
- [ ] TikTok Direct Post audit and verified media prefix remain owner/platform dependencies.
- [ ] Reddit external API approval/commercial agreement; implement connector only against approved scope.
- [ ] LinkedIn company Pages, media and community-management permissions.
- [ ] X, YouTube, Threads and Bluesky official connectors with refresh/revocation and receipts.
- [ ] TikTok Business comments/inbox access and adapter.
- [ ] Webhook authenticity, replay defense and real-time comment synchronization.
- [ ] Per-brand automation policies, escalation rules, quiet hours, and human handoff.
- [ ] Load/queue fairness and minute-accurate scheduling on a guaranteed worker service.

### Syncflow AI
- [x] Shared Gemini/Hugging Face inference preserved; Groq hosted inference added.
- [x] No fabricated fallback output or silent provider switching.
- [x] Consented, brand-scoped reviewed examples influence future prompts (not weight training).
- [x] Export up to 200 examples to JSONL for later supervised fine-tuning.
- [ ] Human evaluation: at least 30 representative prompts across idea/script/reply/planning tasks.
- [ ] Compare candidate models on accuracy, voice, instruction adherence, cost and latency.
- [ ] Private holdout set, dataset deduplication, PII removal and licensing review.
- [ ] Optional small open-model LoRA training experiment on temporary GPU resources.
- [ ] Evaluate trained model versus hosted baseline before deploying it.
- [ ] Provision inference hosting only after account availability and cost are known.

### Production release
- [ ] Finish legacy tenant/permission audit and remove unsafe legacy mock-provider routes.
- [ ] Migrate hard-coded Django signing secret and legacy encrypted tokens without data loss.
- [ ] Privacy, deletion, export and provider revocation flows across all new models.
- [ ] Recoverable migrations/backups, deployment checks, alerts and rollback exercise.
- [ ] Mobile, keyboard, screen-reader and cross-browser live acceptance.
- [ ] Multi-user concurrency and PostgreSQL worker integration tests.
- [ ] Billing/entitlements only after personal pilot succeeds.

## First live pilot

Create a Frank Jane Partner brand. Save audience, voice, boundaries and supported facts.
Plan seven days for two platforms, draft/review five posts, publish one manually and one
through an approved connection, cancel one queued post, and record real receipts.
Use Africa/Lagos initially. A planned calendar slot never implies publication.
Measure consistent useful posts and meaningful replies; do not guarantee follower counts.

## Delivery boundaries

Work is committed to the two existing GitHub main branches. Existing Vercel integration
handles deployment. No new Vercel account/project, subscriptions, paid compute or unsolicited
social posts are created. Live account authorization and provider reviews remain with owner.
Latest request authorizes thorough testing; automated checks run with an isolated in-memory
SQLite database and mocked external providers, never production data. Live user acceptance
remains on Vercel. Unit tests cannot establish real API eligibility or PostgreSQL lock behavior.
