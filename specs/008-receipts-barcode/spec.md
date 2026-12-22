# 008 · Receipt import and barcode lookup (C2-B, C2-A)

**Status:** API and worker built for C2-A and C2-B. Both are off by default. Pending before enabling: ODbL legal review (C2-A), the receipt-accuracy benchmark on the intended retailers and languages (Cycle 2 gate, D-053), and the mobile screens.
**PRD:** §4 (Cycle 2 row and gate: "receipt review accuracy is acceptable … users confirm import"), §11 later-cycle extensions (`receipt_imports`, `receipt_lines`), §13 (receipt OCR row: extraction → normalised candidates → human confirmation; `ReceiptExtractor.extract(asset)`), §14 (data minimisation), FR-03, Part 1d "Live lookups (Cycle 2 barcode scanning)", T51.
**Constitution:** I (a purchase is not stock), II (the receipt is private to the uploader), III (missing nutrient is null), IV (AI only proposes; deterministic fallback; kill switch), V (no network calls under locks), X (ODbL licence respected), XI (optional integrations disable cleanly).
**Decisions used:** D-016, D-040, D-053, D-081, D-090, D-091, D-110, D-119. **Decisions made:** D-125, D-126, D-127, D-128, D-129.

## C2-A · Barcode lookup

`GET /v1/foods/barcode/{gtin}`

1. **Gate:** both the `barcode.lookup.enabled` kill switch (default off) and `OPEN_FOOD_FACTS_ENABLED` (default false, pending legal review) must be on. Otherwise 404 `barcode_unavailable`, and the app falls back to manual entry.
2. **Validate:** GTIN-8, UPC-A (12), EAN-13 or GTIN-14, ASCII digits, mod-10 check digit. Otherwise 422 `invalid_gtin`. The cache key is the code zero-padded to 14 digits.
3. **Cache:** `external_food_cache` (gtin, provider, licence `ODbL`, attribution, source URL, product name, brand, serving, per-100 g nutrients as Decimal strings or null, `fetched_at`, `expires_at`). A found product is cached for 30 days; "not found" for 1 day.
4. **Fetch:** Open Food Facts v2 (`/api/v2/product/{code}?fields=…`) with the configured `User-Agent` and a 5 s timeout. Rate limits are a per-user `barcode.lookup` limit (120/h) and a global `openfoodfacts.global` limit (90/min, below Open Food Facts' 100/min). Both are counted in their own committed transaction, so no lock is held during the HTTP call.
5. **Normalise:** `energy-kcal_100g`, `proteins_100g`, `carbohydrates_100g`, `fat_100g`, `fiber_100g`, `sugars_100g`, `saturated-fat_100g` and `sodium_100g` (g → mg) map to our nutrient codes. Missing, blank, negative or non-numeric values become **null, never 0**. No energy is derived from kJ or from macros.
6. **Return** `source: "open_food_facts"`, `licence: "ODbL"`, `attribution: "© Open Food Facts contributors"`, `cached`, and `needs_confirmation: true`. The user confirms the product and serving before anything is logged. Errors: 404 `product_not_found`; 503 `lookup_failed` (retryable, fall back to manual entry).

**Isolation (T51, D-125):** the foods module never imports or writes `food_sources` or `food_nutrients`. The cache is a separate table holding non-personal product data. Any signed-in request may read or refresh it; nothing else may.

## C2-B · Receipt import

All endpoints are behind `receipts.import.enabled` (default off). When it is off they return 404 `receipts_unavailable`.

| Endpoint | Behaviour |
| --- | --- |
| `POST /v1/receipts` | Raw image body (`image/jpeg`, `png`, `heic` or `webp`), ≤ 10 MB (413 `too_large`). The magic bytes must match the Content-Type (415 `unsupported_image`). A SHA-256 duplicate guard applies per household (409 `duplicate_receipt`, also enforced by a unique index across members). The rate limit is `receipt.upload` (30/day). The image is stored in the private bucket, then the row is written, then the `receipts.extract` job is queued. Returns 202 `processing`. |
| `GET /v1/receipts`, `GET /v1/receipts/{id}` | Your imports; status, retailer and date, `fallback_reason`, `image_available`, and lines with `proposed_ingredient`, `confidence`, your confirmed `ingredient`, `quantity`, `unit`, `status`. |
| `GET /v1/receipts/{id}/image` | Your image (`Cache-Control: private, no-store`). 410 `image_deleted` after retention. |
| `PATCH /v1/receipts/{id}` | Retailer or purchase date. |
| `PATCH /v1/receipts/{id}/lines/{line_id}` | `status: accepted \| rejected`, or edit `ingredient_id`, `quantity`, `unit` (status becomes `edited`). An accepted line needs an ingredient (422 `needs_ingredient`). |
| `POST /v1/receipts/{id}/lines` | A manual line (status `edited`). Used when extraction fell back. |
| `POST /v1/receipts/{id}/accept` | `Idempotency-Key` is required. Every line must be reviewed first (409 `lines_unreviewed` with `line_ids`). Adds **only** `accepted` and `edited` lines through `pantry.service.add_items`: each is a new lot dated the purchase date, with movement kind `import`. Marks the import `completed` and emits `receipt.accepted` (counts only). A second accept returns 409 `already_accepted`. |
| `DELETE /v1/receipts/{id}` | Deletes the image, raw text and lines. Stock already accepted stays. |

### Extraction job (worker)

1. Read the import (no lock). If it is not `processing`, stop (idempotent).
2. Fall back to `needs_manual_entry` with a `fallback_reason` when: the switch is off (`disabled`); there is no API key (`not_configured`, `NullExtractor`); the per-user `ai.calls` soft limit is used up (`ai_quota`, counted in its own transaction); or the extractor fails (`timeout`, `provider_status_*`, `stop_refusal`, `invalid_output`, `unreadable_image`, …).
3. `AnthropicReceiptExtractor`: the `anthropic` SDK, model `settings.ai_receipt_model`, a 30 s timeout and one retry. The image is decoded with Pillow (+ pillow-heif), downscaled to 2000 px and re-encoded as JPEG, **which strips EXIF/GPS**. The request carries a fixed system prompt, the image and one fixed instruction, with a strict JSON-schema output (`output_config.format`) of line items only: text, generic name, quantity, unit, confidence. No user, household or account data is in the prompt. Any stop reason other than `end_turn` is a fallback. The output is re-validated in code: units are normalised (kg → g, l → ml), amounts outside (0, 100000] are dropped, and confidence is clamped to [0, 1].
4. Map each name to a reviewed canonical ingredient by trigram similarity over aliases and canonical names (`pg_trgm`). This is a proposal only, with ≥ 0.3 confidence shown. Lines are written as `proposed`.
5. Emit outbox `ai.call_completed`: task, provider, model, latency, fallback flag and reason, line count, tokens, and cost in USD (from the model's per-MTok price). **No receipt content and no user or household id.**
6. No lock is held during the storage read or the AI call (constitution V). Results are written in a separate short transaction that locks only the import row.

### Privacy and retention (D-126, D-128)

- `receipt_imports` and `receipt_lines` have RLS **own-only**: `user_id = app.current_user_id()`, plus household membership on write. Other members of the same household cannot list, read, view the image of, accept or delete them. They see only the resulting pantry lots.
- Images live in the private bucket under `receipts/<household>/<import>`. A daily `receipts.retention` job deletes images older than 30 days (`image_key` becomes null, `image_deleted_at` is set).
- Account deletion deletes the user's imports and lines; a follow-up `receipts.delete_images` job removes the stored images after the deletion commits. Data export includes receipts and their lines.
- Accept stores only a reference in `idempotency_keys`; a replay re-reads the receipt under RLS. Review and accept work only in the household the receipt was imported into (409 `receipt_other_household`).
- SQL parameters are hidden from exception text and logs (`hide_parameters=True`).

## Acceptance → tests

| Acceptance | Test |
| --- | --- |
| GTIN check digit, lengths and ASCII digits | `test_barcode.py::test_gtin_check_digit_accepts_valid_codes`, `::test_gtin_check_digit_rejects_invalid_codes` |
| Normalisation keeps missing nutrients null; sodium g → mg | `test_barcode.py::test_normalise_keeps_missing_nutrients_null_and_converts_sodium` |
| Disabled switch or setting ⇒ 404, and no HTTP call | `test_barcode.py::test_disabled_switch_or_setting_returns_barcode_unavailable` |
| T51 isolation, ODbL licence and attribution, User-Agent, cache hit | `test_barcode.py::test_t51_lookup_is_cached_in_isolation_with_attribution` |
| Unknown product 404, negatively cached | `test_barcode.py::test_unknown_product_is_404_and_negatively_cached` |
| Invalid GTIN 422; upstream timeout 503 with nothing cached | `test_barcode.py::test_invalid_gtin_and_upstream_failure` |
| Receipts off by default ⇒ 404 | `test_receipts.py::test_receipts_are_off_by_default` |
| Nothing reaches the pantry until accepted; every line reviewed; only accepted or edited lines added (`import` movements); accept once | `test_receipts.py::test_only_accepted_lines_reach_the_pantry` |
| Other members can't read the receipt, image or lines; duplicate image rejected per household | `test_receipts.py::test_receipt_is_private_to_the_uploader_and_duplicates_are_rejected` |
| AI unavailable ⇒ `needs_manual_entry`; manual lines; event without content | `test_receipts.py::test_ai_unavailable_falls_back_to_manual_entry` |
| Extractor timeout, refusal or AI quota ⇒ deterministic fallback | `test_receipts.py::test_extractor_failure_or_quota_is_a_deterministic_fallback` |
| Type sniffing, size limit | `test_receipts.py::test_upload_validation` |
| Images deleted after 30 days | `test_receipts.py::test_retention_deletes_images_after_30_days` |
| Accept replay stores no receipt text | `test_receipts.py::test_accept_replay_never_stores_receipt_text` |
| A receipt from a previous household can't be accepted into a new one | `test_receipts.py::test_receipt_from_a_previous_household_cannot_be_accepted_into_a_new_one` |
| Account deletion removes receipts and their images | `test_receipts.py::test_account_deletion_removes_receipts_and_their_images` |
| Model output re-validated in code | `test_receipts.py::test_parse_items_validates_and_normalises_model_output` |
| Anthropic extractor: stripped JPEG, schema output, no account data, refusal ⇒ fallback | `test_receipts.py::test_anthropic_extractor_sends_only_the_cleaned_image_and_a_schema` |

## Known gaps

- No extraction-accuracy benchmark yet. The Cycle 2 gate requires one on the intended retailers and languages before `receipts.import.enabled` is turned on (D-053, P0-T08).
- The ODbL legal review is required before `OPEN_FOOD_FACTS_ENABLED` is turned on.
- Mobile screens and the generated TypeScript client are not updated here.
- Retailer and purchase date are not extracted (line items only, D-127). The user can set them.
- `receipt_line_reviews` from §11 is folded into line status and confirmed fields (D-126).
