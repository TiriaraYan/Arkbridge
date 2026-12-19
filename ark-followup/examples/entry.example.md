# Billing Webhook Idempotency

Owner pipeline: `billing`
Status: shipped (`a1b2c3d` on `main`)

## Background
Duplicate Stripe webhook retries previously created duplicate invoice rows when the worker timed out after DB insert.

## 4/18 Follow-up (Claude·billing-fix)
**What changed**:
- Added `webhook_events(event_id PRIMARY KEY)` migration and `ON CONFLICT DO NOTHING` guard (`acme-api@a1b2c3d`).
- Enabled nightly retention job `purge_old_webhook_events` (30-day TTL).
- User decision: "Return 200 on duplicate events so Stripe stops retrying; keep rows for 30 days."
**Follow-ups**:
- ▶ 4/21 — Confirm zero duplicate invoices and normal dedup hit rate in production logs; Verify: `python scripts/check_billing_metrics.py --since 72h --readonly`; Expected: `duplicate_invoices=0`, `webhook_5xx=0`; If mismatch: inspect failed `event_id` rows and check worker timeout budget.
  ✅ 4/21 Verified: `duplicate_invoices=0`, `webhook_5xx=0`, `dedup_hits=14`.
- ▶ 5/18 — Confirm 30-day retention cron pruned expired rows without table lock spike; Verify: `python scripts/check_webhook_retention.py --readonly`; Expected: `oldest_row_age_days <= 31` and `last_run_status=ok`; If mismatch: check cron schedule and index on `received_at`.
**Residual risks**: High-burst retries (>500/min) have only been load-tested on staging; monitor DB connection pool during month-end billing peak.
