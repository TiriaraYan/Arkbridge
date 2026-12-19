# Billing webhook idempotency guard

Status: active
Status note: Unit tests green; awaiting approval before running staging DB migration.
Updated: 2026-04-18T14:35:00Z
Objective: Deduplicate retried Stripe webhook events with a unique event_id table so duplicate invoices are never created.
In-flight state: armed

## Scope and non-goals
- In scope: `migrations/0042_webhook_events.sql`, `src/billing/webhook.py`, `tests/test_billing_webhook.py`.
- Non-goals: Backfilling historical invoice records; changing subscription retry backoff.

## Context stamp
- Repo / module: `acme-api` (`billing` pipeline)
- Branch / HEAD / upstream: `feat/webhook-idempotency` @ `a1b2c3d` (upstream: `origin/main`)
- Working-tree ownership:
  - Ours: `migrations/0042_webhook_events.sql` (new), `src/billing/webhook.py` (modified), `tests/test_billing_webhook.py` (modified)
  - Foreign (do not touch): `docs/onboarding.md` (modified before session)
- Authoritative docs read: `docs/billing.md`, `docs/migrations.md`
- Baseline: `pytest tests/test_billing_webhook.py` passed (12/12) before edits
- Intended file scope: 3 files listed above + `docs/billing.md` sync before ship

## Completed and evidence
- Added `webhook_events(event_id PRIMARY KEY, received_at)` migration (`migrations/0042_webhook_events.sql`).
- Wrapped webhook handler in `INSERT ... ON CONFLICT DO NOTHING` guard (`src/billing/webhook.py`).
- Verified locally: `pytest tests/test_billing_webhook.py` → 16 passed, 0 failed (1.4s).

## In flight
- Action: Apply migration `0042_webhook_events.sql` to staging DB via `python scripts/migrate.py --env staging --target 0042`.
- Expected effect: Table `webhook_events` exists on staging and `schema_migrations` records `0042`.
- Verification: Read-only check `python scripts/migrate.py --env staging --status` shows `0042 applied`.
- Retry safety: check-before-retry (migration uses `CREATE TABLE IF NOT EXISTS`, but verify status before rerunning).

## Decisions
- Keep `webhook_events` rows for 30 days via existing nightly cleanup job (confirmed with user).
- Return HTTP `200 OK` on duplicate `event_id` so the webhook provider stops retrying.

## Hazards and unrelated state
- `docs/onboarding.md` has uncommitted foreign edits — keep out of `git add`.
- Do not touch production DB; staging-only verification first.

## Next safe action
After verifying migration `0042` on staging, send one replay test event against staging, confirm single invoice row, then sync `docs/billing.md` and run `/ship`.

## Verification remaining
- Staging replay test (duplicate event returns 200 and creates only 1 invoice).
- 30-day retention cleanup job check (record via `/followup` after shipping).
