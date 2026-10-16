# 013 · User-generated recipes and rights (E13)

**Status:** API built behind `ugc.recipes.enabled` (default off; D-090). E13-T01, T02 and T03 are built and tested. The licence text in the terms of service needs counsel. No mobile UI.
**PRD:** gap 10 (ADR-14), gap 11, FR-07 (nutrition labelling), constitution X. Tests T31, T32, T33.
**Decisions used:** D-063, D-103, D-104, D-140. **Decisions made:** D-166, D-169, D-170, D-173, D-175, D-176.

## Scope

People can author recipes in free text, move them between trust tiers, and remix community recipes with attribution. A public form takes copyright notices, which hide the target pending review, and the repeat-infringer rule applies.

User recipes reuse `recipes`, `recipe_versions` and `recipe_ingredients` with `owner_type = 'user'`. New tables: `ugc_recipe_lines` (each parsed line, with confidence and status) and `ugc_recipe_state` (requested tier, check status and results, near-duplicate score, nutrition status). Rights tables: `rights_notices`, `content_holds`, `user_restrictions` (see 014).

## Tiers (gap 10)

| Tier | Status | Visible to (`app.can_view_recipe`) | Nutrition label | Recommendable | How |
| --- | --- | --- | --- | --- | --- |
| 0 | `draft` | Author's household | "Your estimate" | Household only | Default |
| 1 | `published` | Followers (not blocked, not held) | "Community estimate, unreviewed" | No | Author choice; needs a public profile |
| 2 | `published` | Everyone (not blocked, not held) | "Community estimate, unreviewed" | No | Author choice plus checks |
| 3 | `published` | Everyone | "Reviewed estimate" | Not yet (see gaps) | `POST /v1/admin/moderation/recipes/{id}/feature` only |

A `BEFORE` trigger stops anyone except trust & safety or an editor from setting a user recipe to Tier 3, even through the API role directly.

**Tier 2 checks:** structural checks run synchronously and return 422 `tier_checks_failed` with a `failed` list: at least one step, at least one mapped ingredient, and a hero photo (if any) that is `published`. The worker job `ugc.tier_check` then runs the diet-safety watch list over the text and a MinHash near-duplicate check against published catalog and community recipes. A pass publishes at Tier 2. A match (similarity ≥ 0.8, or a watch-list hit) opens a case and sets `in_review`. A staff `dismiss` promotes the recipe; `remove` withdraws it.

## Ingredient parsing (E13-T01, D-170)

A deterministic grammar reads the quantity (integers, decimals, fractions, mixed numbers, unicode fractions, ranges), the unit (`g`, `kg`, `oz`, `lb`, `ml`, `l`, `tbsp`, `tsp`, `cup`, `pcs`; mass and volume factors are exact), the name and a preparation note. The catalog's own `search_ingredients` (aliases included, reviewed ingredients only) resolves the name.

| Match | Confidence | Status |
| --- | --- | --- |
| Exact name or alias | 0.95 | `auto` |
| Same after singular/plural folding | 0.90 | `auto` |
| Name ends with the ingredient ("red onion") | 0.80 | `auto` |
| Prefix or partial overlap / trigram | 0.50–0.70 | `needs_confirmation` |
| No candidate | 0 | `unmapped` |

Only `auto` and `confirmed` lines become `recipe_ingredients` rows. Nutrition is `complete` only when every line is mapped with an amount and the engine has all four core macros. Otherwise the API returns `{"status": "incomplete", "label": "Nutrition incomplete"}` with every macro null, and `recipe_versions.nutrition_snapshot` stays null, so cooks and posts can't copy partial macros (T32).

## API (`/v1/ugc`)

| Endpoint | Behaviour |
| --- | --- |
| `POST /ingredient-lines/parse` | Preview only |
| `POST /recipes` | Create at Tier 0. Idempotency-Key required. |
| `GET /recipes`, `GET /recipes/{id}` | Your own recipes; any visible recipe. `checks` appears only for the author. |
| `PUT /recipes/{id}` | Saves a new version. A Tier 2 recipe re-runs its checks. |
| `DELETE /recipes/{id}` | Withdraws the recipe; remixes then show "Original recipe removed" |
| `POST /recipes/{id}/lines/{line_id}/confirm` | `{ingredient_id, amount?, unit?}` sets the line to `confirmed` (confidence 1) and recomputes nutrition |
| `PUT /recipes/{id}/tier` | `{tier: 0..3}`. 3 returns 403 `staff_review_required`. A held recipe returns 409 `under_review`. |
| `POST /recipes/{id}/remix` | Shared community recipes only. Catalog recipes return 422 `remix_not_allowed` (licensed content, D-176). |
| `POST /v1/legal/copyright-notices` | Public. See below. |

## Copyright (E13-T03, gap 11, D-169)

- **Licence:** authors grant CookCircle a non-exclusive licence to host, display, format and let others save and remix inside the service. Model training needs `model_training` consent. Counsel must add this text to the terms of service.
- **Notice form:** `POST /v1/legal/copyright-notices` needs no sign-in and no CAPTCHA. It is validated (name, email, target, work description) and rate-limited per keyed IP digest; the raw IP is never stored. A notice is *complete* when it includes a good-faith statement, an accuracy statement and a signature.
- **Worker (`rights.notice_received`):** for a complete notice about community content, the worker places a `rights_notice` hold, which hides the target from everyone except its author and moderators. It also opens a high-priority case and sends the author a system notification. An incomplete notice, or one about licensed catalog content, opens a case without hiding anything.
- **Decisions:** `POST /v1/admin/moderation/rights-notices/{id}/decision` with `upheld` or `rejected`. `rejected` releases the hold. When an author reaches three `upheld` notices within 12 months, posting is suspended until staff lift it (`repeat_infringer`).

## Acceptance → tests

| Acceptance | Test |
| --- | --- |
| Grammar, units and confidence scores | `test_ugc.py::test_line_grammar_quantities_units_and_notes` |
| Below 0.8 needs confirmation; unknown is unmapped | `test_ugc.py::test_parse_preview_flags_low_confidence_and_unmapped_lines` |
| T32: an unmapped line gives "nutrition incomplete" with no macro numbers | `test_ugc.py::test_t32_unmapped_ingredient_means_nutrition_incomplete_and_no_macros` |
| Confirmation maps the line | `test_ugc.py::test_confirming_a_low_confidence_line_maps_it` |
| Tier visibility, structural checks, Tier 3 staff-only (API and trigger) | `test_ugc.py::test_tiers_visibility_and_checks` |
| MinHash ≥ 0.8 goes to review, not a block; dismiss promotes | `test_ugc.py::test_near_duplicate_goes_to_review_not_a_block` |
| Remix attribution; "Original recipe removed" | `test_ugc.py::test_remix_keeps_attribution_until_the_original_is_removed` |
| T31: a Tier 2 recipe never appears in `/v1/recommendations` (and Tier 0 does, for its household) | `test_ugc.py::test_t31_community_recipes_never_reach_recommendations` |
| T33: a complete notice hides the target for all but the author and moderators; the author is notified; a rejected notice restores it | `test_moderation.py::test_t33_complete_notice_hides_target_for_all_but_author_and_moderators` |
| Repeat infringer: 3 upheld notices in 12 months suspend posting | `test_moderation.py::test_three_upheld_notices_in_a_year_suspend_posting` |
| Notices are rate-limited per IP and gated by a switch | `test_moderation.py::test_notices_are_rate_limited_by_ip_and_switch_gated` |

## Known gaps

- **Tier 3 is not recommendable yet.** `recommendations/data.py` loads only catalog Tier 3 (that module is out of scope here). Featured community recipes need a one-line change there, plus a rights record.
- MinHash signatures are computed on the fly against the published corpus. Persist signatures when the corpus exceeds about 5,000 recipes (D-166).
- The licence text and the DMCA agent / Canadian notice-and-notice obligations need counsel.
- There is no community recipe browse endpoint beyond search and profiles.
