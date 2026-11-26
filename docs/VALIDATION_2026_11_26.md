# Validation — 26 November 2026

## Passed

- 22 backend tests: `python manage.py test social.test_personal_publishing ai_agents.test_script_integrity --settings=syncfloww.test_settings --noinput`
- Schema consistency: `python manage.py makemigrations --check --dry-run --settings=syncfloww.test_settings` reports no changes.
- Fresh test database applied all migrations, including social/0015.
- Frontend TypeScript: `npx tsc --noEmit --pretty false`.
- Frontend production bundle: `npm run build` (Vite). Existing large-bundle warning remains (~800 kB uncompressed JS).
- `git diff --check` for both repositories.

Checks cover tenant access, inactive workspaces, stale revisions, approval invalidation,
month boundaries, repeated weekly planning, DST rejection, ICS injection/UTF-8 folding,
example consent/export, deterministic dataset split, AI failures/concurrent edits,
LinkedIn OAuth user binding/one-use state/encryption, duplicate sends/changed payloads,
expiry/uncertain receipts, platform route isolation and existing script integrity.

The previous script test fixture lacked manager privileges. It now uses an OWNER for the
provider-failure scenario and separately verifies MEMBER is forbidden.

## Still requires live acceptance

Real OAuth products/scopes/review eligibility, LinkedIn post receipts, TikTok audit/media,
Facebook connection, real Groq outputs/quality/quota, external scheduled runner activation,
mobile/browser rendering, production PostgreSQL locks and end-to-end scheduled delivery.
Automated checks used an isolated in-memory database and mocked provider responses.
No real account messages or posts were sent. No private production data was used for tests.
No model training or inference server deployment occurred.
