# 010 · Household subscriptions (E17-T01)

**Status:** The server side is built. Still open: the mobile RevenueCat SDK, the paywall, and the notice UI for leaving or renewing.
**PRD:** gap 20 (T45).
**Constitution:** II (household and private scope kept separate), XI (an optional integration disables cleanly).
**Decisions used:** D-080, D-090 (`billing.enabled` defaults to off), D-091 (`revenuecat_webhook_secret` is optional), D-094. **Decisions made:** D-135, D-136, D-137.

## Scope

RevenueCat webhooks are the only input, and our database is the source of truth for access. Any adult member can buy, and the purchase covers the whole household. Out of scope: the client SDK, receipt validation outside RevenueCat, grocery partners (E17-T02) and billing runbooks (E17-T03).

## Data (migration `0009_billing`, additive)

- `subscription_entitlements` has the columns `id`, `household_id`, `purchaser_user_id`, `store`, `product_id`, `status`, `current_period_end`, `last_event_at` and `updated_at`.
  - `status` is one of `active`, `grace`, `expired` or `refunded`.
  - `(purchaser_user_id, store)` is unique.
  - RLS: household members can read their household's rows, and support staff can read all of them.
- `billing_events` has the columns `event_id` (primary key), `type`, `payload` (an allow-listed subset of the event), `received_at`, `processed_at` and `outcome`.
  - RLS: only admin and support staff can read it.
- `app.record_billing_event()` is a SECURITY DEFINER function that only inserts. The API role has no write policy on either table, and the worker applies events.

## API

| Endpoint | Behaviour |
| --- | --- |
| `POST /v1/billing/revenuecat/webhook` | Left out of OpenAPI. Returns 503 `billing_unconfigured` when no secret is set. The `Authorization` header must equal `Bearer <secret>`, compared in constant time; otherwise 401. Body is limited to 64 KB. A new event returns `{"status":"recorded"}` and enqueues `billing.apply_event`. A replay returns 200 `{"status":"duplicate"}` and does nothing. Events are recorded even while `billing.enabled` is off. |
| `GET /v1/billing/entitlement` | Returns 404 `feature_disabled` unless `billing.enabled` is on. Otherwise returns the caller's household entitlement: `{premium, status, until, product_id, purchased_by_me, purchaser_in_household}`. |

## Rules

The event mapping is in D-136. Premium means a status of `active` or `grace`, and `current_period_end > now()`. When the purchaser leaves, the household keeps access until the period ends. The purchaser's new household gets access from the next renewal (D-137). Out-of-order events are ignored by comparing `event_timestamp_ms` with `last_event_at`.

## Acceptance → tests (`services/api/tests/test_billing.py`)

| Acceptance | Test |
| --- | --- |
| Secret required; constant-time bearer match | `test_webhook_needs_a_configured_secret_and_matching_bearer` |
| Replay dedupe; minimal payload | `test_replayed_event_is_a_no_op_and_payload_is_minimal` |
| Reads behind `billing.enabled`; webhook records while dark | `test_entitlement_read_is_behind_the_billing_switch` |
| Members (not just purchaser) see premium; T45 refund removes it for everyone | `test_every_member_sees_premium_and_t45_refund_removes_it` |
| Other households don't see it | `test_outside_household_does_not_see_premium` |
| Renewal extends; plain cancel keeps access; expiration ends it | `test_renewal_extends_and_plain_cancellation_keeps_access` |
| Grace period; stale event can't revive a refund | `test_billing_issue_grace_and_stale_events` |
| Unknown `app_user_id` grants nothing | `test_unknown_app_user_is_recorded_but_grants_nothing` |
| Purchaser leaving keeps access until period end; new household from renewal | `test_purchaser_leaving_keeps_household_access_until_period_end` |
| Transfer moves the entitlement | `test_transfer_moves_the_entitlement` |
