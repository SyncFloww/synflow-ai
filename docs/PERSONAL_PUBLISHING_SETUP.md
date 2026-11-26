# Personal publishing setup and live acceptance

Updated 26 November 2026. Authoritative roadmap: plans/2026-11-26-personal-publishing.md.

## What works without new credentials

The Content calendar in the sidebar supports manual drafts, date planning, approvals,
rescheduling, local-month filtering, manual post receipts and ICS exports across nine platforms.
Writing examples can be saved with consent, used as style context and exported as JSONL.
No social API connection is required for this manual workflow. Existing login/database setup
must work, and the backend build must apply social migration 0015.
AI drafting uses the existing configured provider unless explicitly switched.

## Optional Groq hosted AI pilot

Set in the existing backend Vercel project, Production, then redeploy:

| Variable | Value |
|---|---|
| AI_PROVIDER | groq |
| AI_MODEL | openai/gpt-oss-120b |
| GROQ_API_KEY | Private key from your Groq account; never commit/share in chat |
| AI_DAILY_LIMIT | 30 initially; includes all workspace AI jobs |

This is a candidate baseline, not an empirically proven best model. Groq's official free-plan
limits currently list gpt-oss-120b, gpt-oss-20b and qwen/qwen3.8-27b. Confirm model access and
limits in your account. Do not enable paid billing to complete this pilot. No account/key was
created or provisioned by this change. 429 is a real quota error, not replaced with fake output.
Keep Gemini available by setting AI_PROVIDER=gemini and its corresponding AI_MODEL/key.
Changing provider/model affects all new generation requests, not saved content.

Official references:
- https://console.groq.com/docs/rate-limits
- https://console.groq.com/docs/models
- https://console.groq.com/docs/openai
- https://huggingface.co/docs/hub/spaces-overview

Free API inference is the practical starting point. Current Hugging Face documentation says
CPU Basic has no hourly charge but compute Spaces require a paid plan; do not assume a free
permanent model server. A training notebook/session with occasional GPU access is not an
always-on production endpoint. No model has been fine-tuned or deployed by this increment.

## LinkedIn member text publishing

In LinkedIn Developers, enable Share on LinkedIn and Sign In with LinkedIn using OpenID
Connect. Required scopes: openid, profile, w_member_social. Configure the exact authorized
redirect URL below. LinkedIn may require app/Page verification before enabling products.

Backend Production variables:
- LINKEDIN_CLIENT_ID
- LINKEDIN_CLIENT_SECRET
- LINKEDIN_REDIRECT_URI=https://www.syncfloww.com/social/linkedin/callback
- SOCIAL_TOKEN_ENCRYPTION_KEY: keep the existing stable Fernet key.

Redeploy backend, open /social/linkedin, select brand, connect and finish callback, choose
account, paste reviewed text, select visibility and explicitly confirm before publishing.
Access expiry uses the provider's lifetime. Reconnect after expiry; refresh is not assumed
available to every LinkedIn app. Disconnect cancels queued records locally; revoke external
app access from LinkedIn settings when desired. Text only; no company Page/media/inbox support.
Official APIs:
- https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/share-on-linkedin
- https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/sign-in-with-linkedin-v2
- https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow

## Optional frequent worker without adding a hosting account

The backend repository contains .github/workflows/social-worker.yml. It runs every 15 minutes
at minutes 7,22,37,52, up to five sequential actions, when enabled. GitHub schedules can be
late or skipped; this is approximate, not exact-time publishing. Check Actions quota/availability
for this repository; private repos have plan-dependent runner usage. Do not enable paid overages.

In backend GitHub repository Settings → Secrets and variables → Actions:
1. Secret SYNCFLOW_CRON_SECRET: the SAME value already set as backend CRON_SECRET (32+ chars).
2. Repository variable SYNCFLOW_WORKER_ENABLED=true.
3. Enable Actions if needed, and manually run Social publishing worker to verify it once.

No new Vercel variables are needed if CRON_SECRET is already configured. Existing daily Vercel
cron remains a fallback. Both use the same DB lease. A worker checks approved publication queues,
not editorial calendar slots. If a send result is uncertain, inspect the platform before making
another request; the worker deliberately does not blindly resend it.

## Facebook, TikTok and remaining platforms

Keep existing Facebook/TikTok variables from FACEBOOK_TIKTOK_SETUP.md. Meta review/documents
and TikTok audit/domain approval cannot be supplied through code. Instagram still requires its
existing optional app permissions and a linked business account.

Reddit, X, YouTube, Threads and Bluesky have editorial support and manual post tracking only in
this release. Do not interpret a platform selector as an active API connection. Reddit external
API access requires approval; commercial integrations require separate permission. No Reddit
comments/messages are imported into AI training. References:
- https://developers.reddit.com/docs/guides/faq
- https://redditinc.com/policies/data-api-terms

## Live acceptance checklist

- [ ] Both GitHub main releases deploy successfully; backend migration 0015 applies.
- [ ] Create seven days × two platforms; repeat once and confirm no duplicate slots.
- [ ] Move a draft, switch months, confirm Africa/Lagos dates and times.
- [ ] Generate and edit a draft; approve; edit again and see approval cleared.
- [ ] Open two tabs; edit in one and confirm stale approval/save is rejected in the other.
- [ ] Import ICS into your calendar and verify dates/content; importing twice may duplicate
      events depending on your calendar application. The export is a snapshot, not live sync.
- [ ] Save a consented writing example; export JSONL; remove it and confirm it is absent.
- [ ] Configure Groq (optional), generate a script/idea/calendar draft, verify your voice and facts.
- [ ] Connect LinkedIn tester profile; publish one confirmed text post; inspect real receipt.
- [ ] Queue one post, cancel it, verify no publication; queue another and run worker when due.
- [ ] Try another workspace/user and verify records remain private.

## Known release risks

SQLite automated checks cover API behavior, ownership and mocked provider failures. They do
not validate real social access, provider availability, production PostgreSQL concurrency,
platform review, output quality or precise scheduling. Existing hard-coded Django SECRET_KEY
and legacy OAuth encryption fallback remain priority security debt; do not expose the wider
legacy API as production-ready. Rotate/migrate them in a planned follow-up before public SaaS.

## AI evaluation and training preparation (operator tools)

Backend command (calls real configured provider; consumes its quota, no user data):
`python manage.py evaluate_content_ai --output evaluation.jsonl --limit 10`
Score each result 1–5 for factual accuracy, voice, usefulness and instruction following.
Use the same cases against candidate models, keep results private, and compare before choosing.
The command defaults to one case and never overwrites a report.

After exporting reviewed writing examples and removing personal information:
`python tools/prepare_training_data.py reviewed.jsonl private-training-split`
This validates and deduplicates by answer, requires at least 10 distinct examples, creates a
reproducible 80/20 training/holdout split, and refuses to overwrite output. Ten examples are
only a format-check minimum, not enough to claim a well-trained model. Collect substantially
more diverse examples and score a baseline first. Do not commit datasets or evaluation outputs.
No training run, GPU provisioning, hosted endpoint or model weights are created by these tools.
