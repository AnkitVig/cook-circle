# 007 · Weekly plans, shopping list and leftovers (C2-C, C2-D)

**Status:** API built for C2-C (plans, soft reservations, shopping list with text and PDF export) and the leftovers half of C2-D. Not built: mobile screens and share sheet, household recipe variants (the other half of C2-D).
**PRD:** §4 (Cycle 2 row and gate: "weekly plans represent proposed use rather than actual consumption. Meal-plan reservations cannot make stock negative."), §8 pantry semantics, §11 later-cycle extensions (`meal_plans`, `meal_plan_items`, `inventory_reservations`, `shopping_lists`, `shopping_items`, `leftover_batches`), FR-03 (no invented dates), FR-08.
**Constitution:** I (a plan is not consumption, a purchase is not stock, cooking is not eating), III (Decimal; unknown stays unknown), IV (stock maths in code), V (shared mutations), IX/D-090 (behind `planning.enabled`).
**Decisions used:** D-016, D-081, D-090, D-110, D-111, D-112, D-119. **Decisions made:** D-120, D-121, D-122, D-123, D-124.

## Scope

A household plans meals for a week. Each planned meal holds the known stock it needs as a soft reservation, the week produces a shopping list, and a cook can be linked to the meal it fulfils. Leftovers record the remaining portions of a cook as a separate, cooked-food inventory.

Everything is household-shared (RLS: active members) and behind the `planning.enabled` kill switch (default on). When the switch is off, every endpoint returns 404 `planning_unavailable`.

Out of scope: monthly planning, AI planning helpers (Cycle 4), recipe variants, grocery partner hand-off (D-081: no retailer credentials), and mobile UI.

## API

| Endpoint | Behaviour |
| --- | --- |
| `PUT /v1/meal-plans/{week_start}` | Creates the week's plan (201), or returns it if it exists (200). The week is `week_start` plus 6 days. |
| `GET /v1/meal-plans/{week_start}` | The plan, its items and each planned item's reservation lines. 404 if none. |
| `POST /v1/meal-plans/{week_start}/items` | `Idempotency-Key` is required. Body: `{planned_on, meal_slot, recipe_id \| recipe_version_id, servings, accept_partial?}`. Creates the plan if needed and reserves stock (below). 409 `over_reservation` returns `lines` and writes nothing. 422 `outside_week`; 422 `recipe_not_shared` for a private draft. |
| `PATCH /v1/meal-plan-items/{id}` | `expected_version` is required (409 `stale_version` with `current`). Move the day or slot, change servings (re-reserves), skip (releases), or re-plan a skipped meal (reserves again). `cooked` is set only by a cook. |
| `DELETE /v1/meal-plan-items/{id}` | Releases the item's reservations, then deletes it. |
| `GET /v1/pantry/availability` | Per lot: `quantity`, `reserved`, `available = max(0, quantity − reserved)` (null when the amount is unknown) and `over_reserved`. |
| `POST /v1/meal-plans/{week_start}/shopping-list` | `Idempotency-Key` is required. Creates or refreshes the week's list (below). |
| `POST /v1/shopping-lists` | A free-standing list `{title}`. |
| `GET /v1/shopping-lists`, `GET /v1/shopping-lists/{id}` | Summaries (item and ticked counts); the full list. |
| `POST /v1/shopping-lists/{id}/items` | A manual item `{label?, ingredient_id?, quantity?, unit?}`. |
| `PATCH /v1/shopping-lists/{id}/items/{item_id}` | Tick, untick, relabel or change the amount. **Never changes stock.** |
| `DELETE /v1/shopping-lists/{id}/items/{item_id}` | Removes an item. |
| `POST /v1/shopping-lists/{id}/add-to-pantry` | `Idempotency-Key` is required. `{items: [{item_id, quantity?, unit?, location?}]}`. The explicit "I bought this" action: calls the pantry service, and each line becomes a **new lot** dated today. 409 `already_added`; 422 `needs_ingredient` for free-text items. |
| `GET /v1/shopping-lists/{id}/export.txt` | Plain text for the share sheet and copy: title, then `[ ]` / `[x]` lines. |
| `GET /v1/shopping-lists/{id}/export.pdf` | A small A4 PDF with real text, a document title and `/Lang` (D-124). |
| `GET /v1/leftovers?include_closed=` | Active leftover batches (or all). |
| `POST /v1/leftovers` | `Idempotency-Key` is required. `{cook_event_id, portions?, location?, stored_on?, use_by_hint?}`. `portions` defaults to every portion not already stored. 409 `portions_exceed_batch` (with `available_portions`), 409 `cook_undone`. |
| `PATCH /v1/leftovers/{id}` | `expected_version` is required. Portions (0 means finished), location, `use_by_hint`. |
| `POST /v1/leftovers/{id}/discard` | Marks the batch discarded (idempotent). |
| `POST /v1/cook-events` (existing) | Optional `meal_plan_item_id`. The item must be this household's, still planned, and for the same recipe (422 `unknown_meal_plan_item` or `meal_plan_item_mismatch`, 409 `meal_plan_item_closed`). |

## Reservations (Cycle 2 gate)

- A reservation holds `quantity` of one lot for one planned meal. It is not a stock movement: lot quantities, versions, movements and `pantry_revision` never change because of a plan.
- `available(lot) = max(0, quantity − Σ active reservations)`. A reservation is written only from available stock, so it can never make available stock negative.
- For each recipe ingredient (scaled exactly as cooking scales it): known stock in the recipe's unit is held in cooking's draw order (oldest label date, then purchase date, then creation; D-111). The outcome is `reserved`, `short` (some held, the rest to buy), `check_pantry` (only an unknown amount or another unit is present, so nothing is held and nothing is guessed, D-016) or `not_in_pantry`.
- Any `short` line returns 409 `over_reservation` with every line, and nothing is written, unless `accept_partial` is true. In that case the available amount is held and the rest goes to the shopping list (D-120).
- **Lock order:** membership `FOR SHARE` → plan item `FOR UPDATE` → lots for the recipe's ingredients `FOR UPDATE` in id order. Two concurrent plans cannot both hold the last stock.
- **Database guard:** a `BEFORE INSERT OR UPDATE` trigger on `inventory_reservations` rejects any active reservation that would take a lot's reservations above its known quantity, or that points at a lot of another household, ingredient or unit (D-121).
- Physical stock wins. If a cook or an edit later leaves a lot below its reservations, `available` is clamped at 0 and `over_reserved` is true. Cooking is never blocked by a plan (D-121).

## Cooking a planned meal (D-122)

The cook transaction is unchanged, apart from a read-only check of `meal_plan_item_id`. When set, `cook.confirmed` carries `meal_plan_item_id`. The topic handler enqueues a `planning.mark_cooked` job; that job locks the item, marks it `cooked` with the `cook_event_id`, and releases its reservations (`release_reason = 'cooked'`). It is idempotent: a replay finds the item already cooked. Stock is deducted once, by the cook. Releasing a reservation never deducts anything.

## Shopping list (D-081, D-123)

```
to buy = Σ scaled needs of planned meals
         − active reservations held by this week's meals
         − free (unreserved) known stock in the same unit
```

- More needed, and the household has the ingredient with an unknown amount or in another unit: a `check_pantry` line with **no amount**.
- A to-taste or mixed-unit need: `check_pantry` if the ingredient is present, otherwise `to_buy` with no amount.
- Staples are never assumed (FR-03). Salt that isn't in the pantry is listed.
- Regenerating refreshes only unticked, plan-generated lines. Manual items, ticked items and items added to the pantry are kept, and a ticked ingredient is not listed twice.
- Ticking is a note. Only `add-to-pantry` writes stock, through `pantry.service.add_items` with an idempotency key, the household-scoped `pantry.add:<hid>` scope (D-119), and the usual lots → household lock order.

## Leftovers (D-124)

- A leftover batch is cooked portions from one cook. Active batches of one cook can never exceed its `portions_remaining` (checked under the cook row lock, the same membership → cook order as intake).
- Leftovers never read or write pantry lots, movements or `pantry_revision`. Storing leftovers is not eating them: intake stays a separate private action.
- `use_by_hint` is whatever the household typed. The server never invents it (FR-03).

## Acceptance → tests

| Acceptance | Test |
| --- | --- |
| A plan reserves known stock; physical stock, versions, movements and revision are unchanged; unknown is never reserved | `test_meal_plans.py::test_plan_reserves_known_stock_and_never_changes_physical_stock` |
| Over-reservation is 409 with details and writes nothing; partial holds only what is free; available never negative | `test_meal_plans.py::test_over_reservation_is_409_and_available_never_goes_negative` |
| Concurrent plans cannot both hold the last stock | `test_meal_plans.py::test_concurrent_plans_cannot_both_hold_the_last_stock` |
| The database guard rejects a reservation beyond known stock | `test_meal_plans.py::test_database_guard_rejects_a_reservation_beyond_known_stock` |
| Cooking a planned meal marks it cooked and releases its holds; wrong recipe 422; second link 409 | `test_meal_plans.py::test_cooking_a_planned_meal_marks_it_cooked_and_releases_holds` |
| Stock used after planning: availability clamps at 0 and is flagged | `test_meal_plans.py::test_stock_used_after_planning_clamps_availability_at_zero` |
| Skip releases; re-plan reserves; optimistic version; delete releases | `test_meal_plans.py::test_skip_releases_holds_and_replanning_reserves_again` |
| Plans are household-scoped (T01-style) | `test_meal_plans.py::test_plans_are_household_scoped` |
| Week bounds; idempotent plan creation | `test_meal_plans.py::test_week_bounds_and_plan_creation` |
| Kill switch off ⇒ 404 | `test_meal_plans.py::test_planning_switch_off_hides_planning` |
| A private draft recipe cannot be put in the shared plan | `test_meal_plans.py::test_private_draft_recipes_cannot_go_in_the_shared_plan` |
| List subtracts held and free stock; unknown amounts become "check pantry"; staples listed | `test_shopping_leftovers.py::test_list_subtracts_available_stock_and_flags_unknown_amounts` |
| Enough free stock means nothing to buy | `test_shopping_leftovers.py::test_enough_free_stock_means_nothing_to_buy` |
| Ticking never adds stock; add-to-pantry does, once | `test_shopping_leftovers.py::test_ticking_never_adds_stock_but_add_to_pantry_does` |
| Manual items, regeneration, text and PDF export | `test_shopping_leftovers.py::test_manual_items_regeneration_and_exports` |
| Shopping lists are household-scoped | `test_shopping_leftovers.py::test_shopping_lists_are_household_scoped` |
| Leftovers never touch the pantry; portions bounded by the batch; finish and discard | `test_shopping_leftovers.py::test_leftovers_never_touch_the_pantry` |
| Leftovers are household-scoped and need a live (not undone) cook | `test_shopping_leftovers.py::test_leftovers_are_household_scoped_and_need_a_live_cook` |

## Known gaps

- Mobile screens, the native share sheet and the generated TypeScript client (`make generate-client`) are not updated here.
- Recipe variants (C2-D second half) are not built.
- Undoing a cook does not reopen its planned meal. The meal stays `cooked`, and the household can re-plan it.
- The PDF uses a standard font with WinAnsi encoding. Characters outside it print as `?`, and the PDF is not tagged (D-124).
