# 009 · Media pipeline (E14-T01)

**Status:** The API, worker and tests are built. Still open: a real CSAM provider adapter (with no provider, nothing is published), a classifier, bucket and CDN provisioning, and the CSAM runbook, which needs counsel.
**PRD:** gap 12 (T34, T35), FR-13 baseline, §13.
**Constitution:** X (content rights), XI (secure by default: optional integrations disable cleanly).
**Decisions used:** D-064, D-091, D-094. **Decisions made:** D-130, D-131, D-132, D-133, D-134.

## Scope

Image uploads for avatars, posts, recipes, receipts and chat:

1. Upload into quarantine.
2. The worker re-encodes the image to WebP at 320, 640 and 1080 px, which strips all metadata.
3. CSAM hash matching.
4. Classification.
5. Publication to the public bucket.

Out of scope: video, the moderation queue UI (E14-T04), provider contracts, signed-URL uploads and CDN configuration.

## API

| Endpoint | Behaviour |
| --- | --- |
| `POST /v1/media/uploads` | Rate limited by `media.upload` (60 per hour). Takes `{purpose, content_type, byte_size}`. Allowed types are JPEG, PNG, HEIC and WebP; anything else is 415 `unsupported_media_type`. More than `media_max_bytes` (15 MB) is 413 `media_too_large`. Creates a `pending`, `private` row and returns 201 with `upload {method, url, headers, auth, expires_at}`. |
| `PUT /v1/media/uploads/{id}` | Owner only; other users get 404. Raw body, capped at the declared size. Type is sniffed from magic bytes and must match the declared type (415 `content_mismatch`). Size must match (422 `size_mismatch`). Stores the bytes in quarantine, enqueues `media.process` and returns 202. After processing it returns 409 `upload_closed`, and after the window 410 `upload_expired`. |
| `GET /v1/media/{id}` | Metadata plus variant URLs, for the owner and for staff (editor, trust_safety) through RLS. Pending, blocked and failed assets have no variants. |
| `GET /v1/media/{id}/variants/{size}` | Private WebP bytes after the RLS row check. Only for `clean` and `published` assets. |
| `GET /v1/media/public/{id}/{size}` | Unauthenticated. Serves only `published` + `public` assets; everything else is 404 (T34). |
| `DELETE /v1/media/{id}` | Owner only. Blocked assets return 409 `media_under_review`. Objects are purged by a job. |

## Worker

- `media.process`:
  1. Sniff the bytes again and check the size.
  2. Decode with Pillow (HEIC through pillow-heif). Images over 40 MP are rejected as decompression bombs and the asset becomes `failed`.
  3. Auto-orient, convert to sRGB and rebuild from raw pixels, so no EXIF, GPS, XMP or ICC data survives.
  4. Make WebP variants without upscaling (D-133).
  5. Run the `CsamScanner` on the original bytes. On a match, block the asset and do the steps in D-132.
  6. Store the variants in the private bucket and set the asset to `clean`.
  7. Run the `ContentClassifier`.
  8. Publish if D-134 allows it.
  9. Delete the quarantine original.
- `trust_safety.csam_report_required`: records the reporting obligation in an audit row. This is a stub and sends nothing.
- `media.purge_objects`: deletes storage objects after their rows are gone. It never touches evidence.
- `media.purge_abandoned`: hourly. Removes upload slots that are still pending after their window.

## States

`pending → clean → published`, `pending → blocked` (CSAM, or a classifier block) or `pending → failed` (undecodable or a bomb). With `csam_provider = none`, an asset never goes past `clean`. A provider that is configured but has no adapter leaves the asset `pending`, and the job dead-letters.

## Acceptance → tests (`services/api/tests/test_media.py`)

| Acceptance | Test |
| --- | --- |
| T35: no EXIF/GPS after re-encode; auto-orient; no upscaling | `test_t35_reencoded_variants_have_no_exif_or_gps` |
| T34: pending never publicly fetchable; published is | `test_t34_pending_upload_is_never_publicly_fetchable` |
| D-091: provider none ⇒ nothing published | `test_without_csam_provider_nothing_is_ever_published` |
| Receipt/chat never public | `test_private_purposes_stay_private_even_with_a_scanner` |
| Wrong magic bytes / unsupported type rejected | `test_wrong_magic_bytes_and_unsupported_types_are_rejected`, `test_sniffing_uses_magic_bytes` |
| Oversize rejected | `test_oversize_is_rejected_at_request_and_at_upload` |
| Decompression bomb rejected | `test_decompression_bomb_fails_processing` |
| HEIC accepted | `test_heic_is_accepted_and_converted` |
| Non-owner (housemate, stranger, anonymous) can't read/upload/delete private media | `test_non_owner_cannot_read_upload_or_delete_private_media` |
| Owner delete removes objects | `test_owner_delete_removes_row_and_objects` |
| Upload closed after processing | `test_upload_cannot_be_replaced_after_processing` |
| CSAM match ⇒ blocked, suspended, audit, report job, evidence, never served, prior posts withdrawn | `test_csam_match_blocks_suspends_audits_reports_and_preserves_evidence` |
| Unimplemented provider fails closed | `test_unimplemented_provider_fails_closed` |
