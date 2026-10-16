# 004 · Pantry on the server (E04)

**Status:** API built (E04-T01, E04-T02, E04-T04). Mobile wiring (E04-T03, E04-T05) is not in this spec's build.
**PRD:** FR-03, §8 Pantry semantics, §11 pantry tables and "Critical indexes and integrity", §12, §16.
**Constitution:** I (purchase is not stock), III (Decimal; unknown stays unknown), V (shared mutations), VII (real Postgres).
**Decisions used:** D-016, D-022, D-094, D-095. **Decisions made:** D-110, D-112, D-114, D-117, D-119.

## Scope

Household-shared stock lots replace the device-only prototype pantry. Every member of the active household reads and edits the same lots. Each committed stock change appends an `inventory_movements` row, increments `households.pantry_revision` and writes a `pantry.changed` outbox event in the same transaction.

Out of scope: receipts and barcodes (Cycle 2), costs, automatic expiry prediction, mobile screens.

## API

| Endpoint | Behaviour |
| --- | --- |
| `GET /v1/pantry` | Active household's lots joined with the ingredient (slug, name, emoji, category, is_staple), `quantity` (decimal string or null), unit, presence state, location, dates, `version`, `use_soon_hint`, plus `pantry_revision`. |
| `POST /v1/pantry/items` | `Idempotency-Key` required. Adds `{ingredient_id, quantity?, unit?, location?, purchased_on?, label_date?, label_date_type?, opened_on?, new_lot?}` items. The response gives a per-item outcome: `created`, `existing` or `amount_filled`. Status is 201 if a lot was created, otherwise 200. |
| `PATCH /v1/pantry/lots/{id}` | `expected_version` is required. A mismatch returns 409 `stale_version` with `current`. `quantity: null` means the amount is unknown. Omitted fields are unchanged. |
| `DELETE /v1/pantry/lots/{id}` | Optional `?expected_version=`. Writes a `remove` movement, then deletes the lot. |

## Rules

1. **Unknown stays unknown.** Adding without a quantity creates `presence_state = unknown_amount` with a null quantity. A movement on an unknown amount has a null delta.
2. **No duplicate lots from duplicate taps (D-110).** With `new_lot: false` (the default), an ingredient that already has a non-empty lot returns that lot unchanged. The exception: if that lot's amount is unknown and a quantity is supplied, the amount is filled in. A known amount is never overwritten by a tap. `new_lot: true` records a separate purchase, for example two spinach purchases with different dates. Concurrent adds of the same ingredient are serialized with a transaction-scoped advisory lock.
3. **Staples are never assumed.** Nothing is added that the client did not send.
4. **Optimistic correction.** Each edit bumps `version`, and a stale `expected_version` returns 409 with the current state.
5. **Movements are append-only.** The API role has only SELECT and INSERT policies on `inventory_movements`. Removing a lot leaves its movements in place: the lot reference becomes NULL and the ingredient and amounts stay (D-114).
6. **"Use soon" is a heuristic (D-117).** It is true when the label date is within 3 days, or when `created_at + ingredient.use_soon_days` falls within 2 days, measured in the household's time zone. It is never a food-safety claim.
7. **Scope.** RLS (`app.is_household_member(household_id)`) and the API both filter by the active household. Writes re-check membership under a `FOR SHARE` row lock (D-112).

## Acceptance → tests (`services/api/tests/test_pantry.py`)

| Acceptance | Test |
| --- | --- |
| Unknown quantity remains unknown; staples not assumed (FR-03, T02) | `test_unknown_amount_stays_unknown_and_nothing_is_added_implicitly` |
| "Use soon" heuristic (E04-T04) | `test_use_soon_hint_is_a_heuristic_from_label_date` |
| Duplicate taps make no duplicate lots; two spinach purchases are separate lots | `test_duplicate_taps_do_not_duplicate_lots_but_new_lot_does` |
| Retries replay; key reuse with another body is 422; missing key is 400 | `test_same_idempotency_key_replays_without_new_rows` |
| Correct stock; stale version is 409; null-delta movement for unknown | `test_patch_with_stale_version_is_409_with_current_state` |
| Remove stock; append-only movement; outbox | `test_remove_lot_keeps_an_append_only_movement` |
| T01: another household can't read or patch (API and RLS) | `test_t01_other_household_cannot_see_or_change_lots` |
| Shared pantry; removed member loses access (FR-02) | `test_shared_household_sees_same_pantry_and_removed_member_loses_it` |
| Unknown ingredient rejected | `test_unknown_ingredient_is_rejected` |
