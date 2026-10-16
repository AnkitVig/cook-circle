# 006 · Cooking and intake (E06)

**Status:** API built for E06-T01, T02 and T03. E06-T04 is partial: manual entry works, and catalog food returns 501 until the nutrition engine lands. E06-T05 is partial: the server day summary exists, the day-view UI does not.
**PRD:** FR-08, FR-09, §8, §11 (pantry, cooking and nutrition tables; "Cooking transaction"), §12, §16, Part 1d (snapshot format, T49).
**Constitution:** I (cooking is not eating), II (intake private), III (Decimal; null is never 0), V (shared mutations).
**Decisions used:** D-016, D-022, D-094, D-095. **Decisions made:** D-111, D-112, D-113, D-115, D-116, D-118, D-119.

## Scope

Server-side cook confirmation ports `apps/mobile/src/domain/kitchen.ts` (planDeductions, applyDeductions, reverseDeductions) and extends it to several lots per ingredient. This spec also covers the private diary: portions of a cooked batch, manual food entries, amendments with revisions, and a day summary.

Out of scope: substitutions and extra ingredients beyond the recipe, waste logging, catalog-food logging (501 hook), recording batch weight, and mobile UI.

## API

| Endpoint | Behaviour |
| --- | --- |
| `POST /v1/cook-events/preview` | `{recipe_version_id \| recipe_id, servings, used?}` returns a per-ingredient plan (`deducted`, `insufficient`, `verify_remaining`, `not_in_pantry` or `skipped`, with before and after values and per-lot takes). Nothing is written. |
| `POST /v1/cook-events` | `Idempotency-Key` is required. The body is the preview body plus `accept_shortfall` and `impression_id`. Returns 201 with the event and plan. An insufficient line without `accept_shortfall` returns 409 `insufficient_stock` with `plan`, and nothing is written. |
| `POST /v1/cook-events/{id}/undo` | `Idempotency-Key` is required. Compensating `undo` movements restore what was deducted, re-creating a lot that was removed. Returns `dependent_intake_entries`. A second undo with a new key returns 409 `already_undone`. |
| `GET /v1/cook-events?limit=` | Household history: recipe title and emoji, servings, portions remaining, actor display name, status. |
| `POST /v1/intake` | `Idempotency-Key` is required. Kinds: `cook_portion {cook_event_id, portions}`, `manual {label, kcal?, protein_g?, carb_g?, fat_g?}`, and `catalog_food` (501 `not_yet_available`). Optional `consumed_at`, `local_date` and `meal_slot`. |
| `PATCH /v1/intake/{id}` | Changes your own entry and writes an `intake_revisions` row with the previous and new state. |
| `DELETE /v1/intake/{id}` | Tombstone (`status = deleted`) plus a revision. Unused portions return to the batch. |
| `GET /v1/me/intake?date=` | Your active entries for a local day. |
| `GET /v1/me/intake/summary?date=` | `basis: "logged_food"`. Per core nutrient: `total` (sum of known values), `known_entries`, `incomplete_entries`, plus `is_partial`. |

## Cook transaction (§11; constitution V)

1. Re-check active membership under `FOR SHARE` (T13).
2. Claim the idempotency key: `(user, "cook.confirm", key)`. A concurrent duplicate waits, then replays the stored response.
3. Load the recipe version through RLS.
4. `SELECT … FOR UPDATE` the household's lots for the recipe's ingredients, ordered by id.
5. Recompute the plan under the lock (D-111).
6. If any line is insufficient and `accept_shortfall` is false, return 409 and roll back everything, including the key claim.
7. Write `cook_events`: `servings_made`; `portions_remaining = servings`; `nutrition_snapshot` = the version's per-serving snapshot copied as-is, or null; `operation_key = user:key`. Then write `cook_ingredient_usage` (one row per lot taken, or one row per ingredient), `cook` movements and lot balances.
8. Increment `pantry_revision`. Write outbox `pantry.changed` and `cook.confirmed`. The `cook.confirmed` payload carries ids only, never nutrition values.
9. Commit. No network calls are made while locks are held.

Cooking never writes intake for anyone.

## Intake rules

- A `cook_portion` entry's snapshot is the batch's per-serving snapshot × portions, as exact Decimal strings (D-115). A missing nutrient stays null. Logging locks the shared cook row and decrements `portions_remaining`. Asking for more than remains returns 409 `portion_exceeds_batch`. Logging against an undone cook returns 409 `cook_undone`. The pantry is never touched.
- `local_date` is `consumed_at` (default: now) in the profile's time zone. An explicit `local_date` override is honoured (§16).
- Summary totals cover active entries for that local date only. An entry missing a nutrient is left out of that nutrient's total and counted in `incomplete_entries` (T49). A total is null, not 0, when no entry has the nutrient (D-116).
- Intake is private. RLS restricts it to `user_id = app.current_user_id()`, and every query also filters by the caller.

## Acceptance → tests

| Acceptance | Test |
| --- | --- |
| Preview writes nothing; unknown is verify_remaining; staples not assumed | `test_cooking.py::test_preview_outcomes_and_writes_nothing` |
| T06: unit mismatch is verify_remaining, never converted | `test_cooking.py::test_t06_unit_mismatch_is_verify_remaining_never_a_guess` |
| Known stock deducted exactly in Decimal; unknown stays unknown; snapshot copied | `test_cooking.py::test_unknown_stays_unknown_and_known_is_deducted_exactly` |
| Several lots: oldest label date first | `test_cooking.py::test_draws_from_several_lots_oldest_label_date_first` |
| Insufficient is a reviewable 409 with no rows; accepted sets the lot to 0 | `test_cooking.py::test_insufficient_is_409_and_writes_nothing_unless_accepted` |
| T07: two concurrent cooks on the last 200 g: one deducts, the other gets 409 | `test_cooking.py::test_t07_two_concurrent_cooks_cannot_take_the_same_last_200g` |
| T07: both accept the shortfall: never negative | `test_cooking.py::test_t07_concurrent_cooks_accepting_shortfall_never_go_negative` |
| T10: same key gives the identical response and no new rows; concurrent duplicates collapse | `test_cooking.py::test_t10_retry_with_same_key_returns_identical_result_and_writes_nothing` |
| Outbox carries ids, not nutrition | `test_cooking.py::test_cook_confirmed_event_carries_ids_but_no_nutrition` |
| Undo is compensating; double undo is 409; same-key replay | `test_cooking.py::test_undo_restores_with_compensating_movements_once` |
| Undo re-creates a removed lot | `test_cooking.py::test_undo_recreates_a_lot_removed_after_cooking` |
| T01: another household can't cook with or undo your stock | `test_cooking.py::test_t01_other_household_cannot_cook_with_or_undo_your_stock` |
| T13: removed member can no longer cook household stock | `test_cooking.py::test_t13_removed_member_can_no_longer_cook_household_stock` |
| `used` limited to recipe ingredients; exactly one recipe reference | `test_cooking.py::test_used_must_reference_recipe_ingredients` |
| Planner properties: never negative, exact takes, no guessing | `test_planner.py` (Hypothesis) |
| T08: 0.5 of a 4-serving batch logs exactly half a serving; pantry untouched | `test_intake.py::test_t08_half_portion_of_four_serving_batch_logs_exactly_half_and_never_touches_pantry` |
| T08: household cook logged once; several occasions; no automatic logs | `test_intake.py::test_t08_household_cook_logged_once_and_only_by_explicit_choice` |
| T01: another member can't read or change my intake (API and RLS) | `test_intake.py::test_t01_another_member_cannot_read_or_change_my_intake` |
| T09: manual entry keeps nulls; pantry unchanged | `test_intake.py::test_t09_manual_entry_keeps_missing_nutrients_null_and_leaves_pantry_alone` |
| T49: partial totals | `test_intake.py::test_t49_partial_day_totals_exclude_missing_values_and_count_them` |
| Amendments preserve revisions; delete is a tombstone | `test_intake.py::test_edit_writes_revision_and_delete_is_a_tombstone` |
| Undo with dependent intake: reported, never edited | `test_intake.py::test_undo_reports_dependent_intake_but_never_edits_it` |
| T14: local date from the profile time zone; explicit override | `test_intake.py::test_t14_local_date_uses_profile_time_zone_with_explicit_override` |
| Idempotent retry; catalog_food returns 501 | `test_intake.py::test_intake_retry_is_idempotent_and_catalog_food_is_not_yet_available` |

## Known gaps

- Substitutions, extra ingredients, waste, and `batch_weight_g` (gram-based portions) are not built.
- `catalog_food` needs the nutrition engine's service interface. The TODO hook is in `intake/routes.py`.
- T13's true race (removal committing mid-transaction) is guarded by the `FOR SHARE` membership lock but is not tested with an interleaving harness.
