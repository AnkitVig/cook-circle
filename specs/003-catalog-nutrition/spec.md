# 003 — Catalog, nutrition and content (E03)

Lightweight epic spec (D-092). Sources: `docs/requirements.md` §8, §11 (catalog tables), FR-03, FR-07, FR-09, FR-12 and Appendix Part 1d. Constitution III (truthful data), IV (deterministic nutrition maths), V (shared mutations) and X (content rights) apply throughout.

## Scope

In scope (server only, `services/api`):

- **Seed** (`catalog/seed_data.py`, `catalog/seed.py`, `cli seed`): all 65 starter ingredients and 19 draft recipes ported from `apps/mobile/src/domain/{catalog,recipes}.ts`. The brief said 63 and 18; the files contain 65 and 19. Ingredients get meal types and categories, use-soon days, unit conversions to grams, allergen links, diet tags and one owned content-rights row. The seed refuses to run in staging and production.
- **CNF 2015 import** (`catalog/importers/cnf.py`, `cli download-cnf`, `cli import-cnf`): download plus checksum, raw staging, a per-100 g code map, then upserts of `food_sources` and `food_nutrients`. Idempotent.
- **Mapping proposals** (`cli propose-mappings`) from curated CNF terms. Mappings stay proposed until a reviewer approves them, or until `--dev-approve-mappings` is used in local/test.
- **Nutrition engine** (`nutrition/engine.py`, `nutrition/rounding.py`): Decimal maths, conversions, per-serving snapshots in the Part 1d shape, portion scaling, and nutrients for an amount of a catalog food.
- **Public catalog API**: ingredients typeahead and detail, recipe list and detail (scaled), food search and food amounts.
- **Staff catalog API**: ingredient, alias, allergen and conversion CRUD; recipe drafts and versions; review; publish gate; withdraw; mapping queue with approve, reject and re-point.

Out of scope here (tracked in `docs/task-list.md`): the FDC import, the monthly release-check worker job, the release diff, the admin web UI, the mobile switch to the server catalog (E03-T07), and the content workstream (E03-C1).

## Endpoints

| Method and path | Who | Notes |
| --- | --- | --- |
| `GET /v1/ingredients?q=&cuisine=&category=&limit=` | anyone | Names and aliases, ranked: exact, prefix, word prefix, contains, then trigram. `matched_alias` shows why a hit matched ("jeera" finds Cumin seeds). |
| `GET /v1/ingredients/{id}` | anyone | Adds conversions and the reviewed mapped food. |
| `GET /v1/recipes?cuisine=&meal_type=` | anyone | Published only. |
| `GET /v1/recipes/{id_or_slug}?servings=` | anyone; staff can preview drafts | Scaled amounts; `nutrition` (per serving) and `nutrition_for_servings`; `review_state`, `review_label`, `source`, `nutrition_attribution`. Returns 410 when withdrawn. |
| `GET /v1/foods/search?q=` | anyone | Foods with a reviewed mapping, plus their source label. |
| `GET /v1/foods/{id}?amount=&unit=` | anyone | Snapshot for the amount, or 422 `no_conversion`. |
| `POST /v1/admin/ingredients`, `PATCH /v1/admin/ingredients/{id}` | editor | |
| `POST`/`DELETE /v1/admin/ingredients/{id}/aliases[/{alias_id}]` | editor | 409 `alias_taken` |
| `PUT`/`DELETE /v1/admin/ingredients/{id}/allergens/{code}` | editor | |
| `PUT /v1/admin/ingredients/{id}/conversions/{unit}` | nutrition_reviewer | |
| `POST /v1/admin/recipes`, `POST /v1/admin/recipes/{id}/versions`, `GET /v1/admin/recipes/{id}` | editor | |
| `GET /v1/admin/recipe-versions/{id}/publish-check`, `POST .../review` | editor | |
| `POST /v1/admin/recipes/{id}/publish`, `POST .../withdraw` | editor | Gate rules in D-106; outbox `recipe.published` and `recipe.withdrawn`. |
| `GET /v1/admin/mappings`, `POST /v1/admin/mappings`, `POST .../{id}/approve`, `.../reject`, `.../repoint` | nutrition_reviewer | Supersede chain (D-107). |

Every admin route requires a staff role and an aal2 session; RLS enforces the same rule. Every admin write is audited. Admin POSTs take an `Idempotency-Key`.

## Acceptance and tests

| ID | Acceptance | Test |
| --- | --- | --- |
| T46 | Re-importing the same CNF release changes zero rows | `test_t46_reimporting_the_same_release_changes_zero_rows`; also checked against the real 2015 release (0 changed) |
| T47 | Assumed zero is stored as 0 with its flag; missing stays absent and shows as null | `test_t47_assumed_zero_is_stored_as_zero_and_missing_stays_absent` |
| T06/T32 | An unmapped ingredient makes the recipe partial, with null macros and never 0 | `test_t06_t32_unmapped_ingredient_is_partial_and_never_zero`, `test_seeded_snapshots_complete_partial_and_never_zero` |
| T48 | Scaling from 1 to 1.5 portions matches the server | `test_t48_scaling_one_to_one_and_a_half_portions_is_consistent`, `test_recipe_scaling_is_deterministic_and_nutrition_scales_t48` |
| T52 | Re-pointing a mapping leaves existing snapshots unchanged | `test_t52_repointing_a_mapping_never_changes_existing_snapshots` |
| FR-07 | Doubling the yield doubles amounts; a missing conversion never yields an exact figure; source attribution stays visible | scaling test, `test_no_conversion_means_missing_not_guessed`, `test_food_search_and_amounts`, anonymous detail test |
| FR-12 | Publishing needs rights, review and mapping coverage; withdrawal hides the recipe; every privileged edit is audited | `test_publish_gate_*`, `test_publish_blocks_*`, `test_withdraw_hides_recipe_and_emits_outbox_event` |
| FR-12 | Non-staff and aal1 staff get 403; editors and nutrition reviewers have separate roles | `test_admin_endpoints_require_staff_role_and_mfa` |
| FR-03 | Alias search ("jeera" finds cumin); prefix matches rank first | `test_ingredient_typeahead_aliases_and_prefix_ranking` |
| Part 1d | Display rounding: 5 kcal, 1 g (0.1 g below 1 g), 5 mg | `test_display_rounding_rules` |

All tests run on real Postgres (testcontainers). Nutrient values in tests come from the synthetic fixture `tests/fixtures/cnf/` (generator `make_fixture.py`); none of them are real CNF data.

## Decisions used

D-010, D-013, D-014, D-015, D-016, D-055 (recipes must be published and trust tier 3 to be candidates), D-090, D-091, D-095. New: D-100 to D-109.

## Open items

- Dietitian confirmation of the rounding and of the editorial conversion estimates (E03-C1, O-006).
- FDC import for ingredients the CNF lacks: paneer, garam masala, curry leaves, vegetable stock.
- Cooking yield (water absorption and oil retention) is recorded only as assumption text; batch weights arrive with cooking (E06).
