# 014 · Diet-culture safety and moderation (E14-T03, E14-T04)

**Status:** API built and tested. Reports are available when either `social.enabled` or `ugc.recipes.enabled` is on; staff tools are always available to `trust_safety` (aal2). E14-T01 (media pipeline) and E14-T02's platform verifiers are not part of this spec. Attestation is *enforced* on posting, commenting and following whenever `ATTESTATION_ENFORCE=true`.
**PRD:** FR-13, gap 13, §13 (AI triage only, humans decide), Apple guideline 1.2. Tests T36, T37.
**Constitution:** IV (deterministic safety), VIII (no extreme-diet nudges), XI (report, block, filter; staff MFA and audit).
**Decisions used:** D-023, D-024, D-063. **Decisions made:** D-167, D-168.

## Diet-culture safety (E14-T03)

- **Product rules:** there is no public weight data. No endpoint sorts by calories, and no leaderboards exist. Post macros are hidden by default (012). No serializer exposes intake or targets (T36, tested on every public surface).
- **Watch list (D-167):** trust & safety maintain the list, and it is never committed. It is loaded from `COOKCIRCLE_WATCHLIST_FILE`, then `COOKCIRCLE_SECRETS_DIR/watchlist_terms`, then `WATCHLIST_TERMS` (comma-separated). It reloads when the file or variable changes. Matching is a whole word or phrase on normalized text (NFKC, casefold, accents stripped, look-alike digits and symbols folded) plus whole hashtags. With no list configured, nothing matches.
- **Signals:** a match in a caption, comment or recipe text opens a **high-priority** case (`source = watchlist`) with the matched terms stored only as evidence. The content is not removed automatically. Matching posts never appear in "For you".
- **Search interstitial (T37):** `POST /v1/community/search {q, ack_interstitial}` checks the query (POST so search terms never reach URL access logs). On a match it returns the NEDIC interstitial (NEDIC 1-866-633-4220, nedic.ca; 9-8-8) with `results_withheld: true` and no results. The person can continue with `ack_interstitial: true` to get filtered results; the interstitial is still included. Results whose text matches the list are always filtered out.

## Moderation (E14-T04, D-168)

**Tables:** `reports`, `moderation_cases` (at most one open case per target, enforced by a partial unique index), `moderation_actions`, `appeals`, `content_holds`, `user_restrictions`. Evidence is kept when an account is deleted.

**Reports:** `POST /v1/reports` takes `{target_type: post|comment|profile|recipe|message, target_id, reason, details?}` and requires an Idempotency-Key. It is rate-limited by `report` (20 per hour). The target must be visible to the reporter. You can't report your own content (422). `message` returns 404 until chat exists. Duplicate open reports from the same person are collapsed. Each report opens or escalates the case through `app.open_moderation_case`, which never lowers priority and only shortens the SLA.

| Reason | Priority | SLA |
| --- | --- | --- |
| `csam`, `self_harm` | urgent | 1 h; the target is hidden at once pending review (worker `moderation.urgent_report`) |
| `eating_disorder`, `impersonation`, `copyright`, `harassment`, `hate`; watch-list hits; complete rights notices | high | 24 h |
| Everything else | normal | 72 h |

**Appeals:** `GET /v1/me/moderation` lists decisions about your content; open reports are never revealed. `POST /v1/me/moderation/{case_id}/appeal` allows one appeal per case, with a 72 h SLA.

**Staff (`/v1/admin/moderation`, `trust_safety` role, aal2; every call audited, reads included):**

| Endpoint | Behaviour |
| --- | --- |
| `GET /cases?status=&priority=` | Queue ordered by urgency, then SLA, with an `overdue` flag |
| `GET /cases/{id}` | Evidence, reports, actions, a target preview, and whether the target is hidden |
| `POST /cases/{id}/actions` | `hide`, `restore`, `remove`, `warn`, `suspend_posting` (with `suspend_days`) or `dismiss`. Idempotency-Key required. The owner is notified, and reports are closed. |
| `GET /appeals`, `POST /appeals/{id}/decision` | `overturned` restores the content and lifts that case's restrictions |
| `GET /rights-notices`, `POST /rights-notices/{id}/decision` | See 013 |
| `POST /recipes/{id}/feature` | Tier 3 (see 013) |
| `PUT /profiles/{user_id}/verification` | Staff-only verification badge |
| `DELETE /restrictions/{id}` | Lift a suspension |

**Action semantics:** for posts and comments, `hide` sets `hidden_by_moderation`, which the author still sees as `moderation_state`. For recipes and profiles, `hide` places a `moderation` hold. `remove` sets a post to `deleted`, turns a comment into a tombstone, withdraws a recipe, and holds a profile.

## FR-13 checklist status

| Item | Status |
| --- | --- |
| Age gate and store rating | Gate done (T38); questionnaires are manual |
| Report, block and mute on every UGC surface | Done (`test_report_block_and_mute_work_on_every_surface`) |
| Attestation enforced on posting, commenting, following | Done when `ATTESTATION_ENFORCE=true`; platform verifiers are E14-T02 |
| CSAM hash matching before visibility | E14-T01 (not built); media must already be `published` to attach |
| Diet-safety guideline, watch list and interstitial | Code done; the guideline text needs dietitian review |
| Macros hidden unless opted in per post | Done (T27) |
| Social deletion semantics tested | Done (T39) |
| Named moderation owner, coverage hours, appeal SLA | SLAs in code; staffing is an ops task |

## Acceptance → tests

| Acceptance | Test |
| --- | --- |
| Staff role and aal2 required | `test_moderation.py::test_moderation_endpoints_need_trust_safety_with_mfa` |
| Report, queue, hide, notify, appeal, overturn, audit | `test_moderation.py::test_report_hide_appeal_overturn_with_sla_and_audit` |
| Remove, suspend posting, lift | `test_moderation.py::test_remove_suspend_and_lift` |
| Priority reasons; urgent reports hide at once | `test_moderation.py::test_priority_reasons_and_urgent_reports_hide_at_once` |
| Report rate limit | `test_moderation.py::test_reports_are_rate_limited` |
| T36 | `test_social_posts.py::test_t36_public_surfaces_never_return_intake_targets_or_weight` |
| T37: the interstitial comes before any results | `test_feed.py::test_t37_watchlist_search_shows_the_nedic_interstitial_before_results` |
| Watch-list hit opens a priority case and the content stays up | `test_feed.py::test_watchlist_text_opens_a_priority_case_without_logging_terms` |
| Watch list loads from a secret file | `test_feed.py::test_watchlist_is_loaded_from_a_secret_file` |

## Known gaps

- No AI-assisted triage yet. When it arrives it may only reorder the queue.
- No classifier signals: watch-list matching only.
- The admin web UI for the queue is not built.
