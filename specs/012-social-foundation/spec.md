# 012 · Social foundation (E12)

**Status:** API built behind kill switches that default to off (`social.enabled`, `social.posting.enabled`; D-090, D-160). E12-T01, T02, T03, T04 and T06 are built and tested. E12-T05's age gate already exists (T38, `identity/`); the store questionnaires are still open. No mobile UI yet.
**PRD:** FR-13, gap 8 (ADR-13), gap 9, gap 15, gap 4. Tests T27, T28, T29, T30, T36, T39, T40.
**Constitution:** II (privacy scopes), VIII (no guilt or extreme-diet nudges), XI (UGC report, block and filter; attestation).
**Decisions used:** D-024, D-060, D-061, D-090, D-091, D-096, D-097. **Decisions made:** D-160 to D-165, D-178, D-179.

## Scope

Public identity, the social graph, posting a cook, reactions, comments, tags and social deletion semantics. Migration `0011_community.py` adds every table with RLS enabled.

Out of scope: the media pipeline (E14-T01). Posts accept only media that is already `published`. Also out of scope: DMs (Cycle 4), contact-book suggestions, and mobile screens.

## Data (migration 0011)

| Table | Notes |
| --- | --- |
| `public_profiles` | `handle citext unique`, `^[a-z0-9_.]{3,24}$` (stored lowercase), display name of 50 characters or fewer, bio of 280 or fewer, `is_private`, `verified_kind` (a trigger lets only staff set it), `handle_changed_at` |
| `reserved_handles` | Seeded with brand, staff, system and partner words. Confusable spellings are caught by a skeleton check in code. |
| `handle_holds` | A released handle is held for its previous owner for 14 days |
| `follows`, `follow_requests`, `blocks`, `mutes` | Directed. A user cannot target themselves. |
| `public_activities` | Gap 8 shape, plus an internal `household_id` (tag eligibility, never serialized) and `deleted_at` |
| `public_activity_media`, `activity_tags`, `activity_reactions`, `activity_comments`, `activity_counters` | Reactions: one per person per post. Comments: threaded one level deep, with tombstones. Counters: written by the worker only. |

RLS helpers (`SECURITY DEFINER`, `search_path = app, pg_temp`): `is_blocked_between`, `has_blocked`, `follows_user`, `is_private_account`, `is_content_held`, `is_tagged_in`, `cook_event_access`, `is_active_member`, `follow_counts`, `handle_in_use`.

## API

All routes are under `/v1` and require a signed-in user. With `social.enabled` off, every route returns 404 `feature_disabled`.

| Endpoint | Behaviour |
| --- | --- |
| `GET /public-profiles/handle-availability?handle=` | `{available, message}`. Reserved, taken and held handles all get the same neutral message. |
| `GET/POST/PATCH/DELETE /me/public-profile` | Opt-in. A handle can change once per 30 days (409 `handle_change_too_soon` with `next_change_at`). The old handle is held for 14 days. Making the profile public approves all pending requests. Deleting the profile leaves the community. |
| `GET /profiles/{handle}` | Profile, counts and the relationship. `posts_visible` is false for private accounts you don't follow and for people you blocked. Returns 404 if they blocked you. |
| `GET /profiles/{handle}/posts?cursor=` | Keyset-paginated |
| `PUT/DELETE /follows/{handle}` | Follow, or send a request to a private account. Attested and rate-limited (`social.write`). |
| `DELETE /followers/{handle}` | Remove a follower |
| `GET /me/follow-requests`, `POST /me/follow-requests/{handle}/approve\|decline` | |
| `PUT/DELETE /blocks/{handle}`, `GET /me/blocks` | A block deletes follows and requests both ways in one transaction, under a per-pair advisory lock |
| `PUT/DELETE /mutes/{handle}`, `GET /me/mutes` | One-way and invisible |
| `POST /posts` | `{cook_event_id, caption ≤500, visibility, show_macros=false, media_ids ≤4, tag_user_ids}`. Requires `social.posting.enabled`, attestation, a public profile, no posting suspension and an Idempotency-Key. |
| `GET/PATCH/DELETE /posts/{id}` | Visibility and macro changes apply on the next read. Delete sets the status to `deleted`. |
| `PUT/DELETE /posts/{id}/reaction` | `like`, `yum` or `want_to_cook`. Writes an outbox `social.reaction_changed` event. |
| `GET/POST /posts/{id}/comments`, `DELETE /comments/{id}` | Comments of 1000 characters or fewer, one reply level. The comment's author or the post's author can delete. Writes an outbox `social.comment_changed` event. |
| `GET /me/tag-requests`, `POST /posts/{id}/tag/accept\|decline` | |

## Rules

- **Projection (gap 8, D-060, D-163):** a post may reference a cook only if the poster is an active member of the cook's household at posting time. The membership row is locked `FOR SHARE`. Another household's cook gives 403 `not_a_member`, which covers T28. `macro_snapshot` is copied from the recipe version's per-serving snapshot, and only when `show_macros` is true and the snapshot is complete. Intake, targets, pantry and the household are never read.
- **Tags:** you can tag only active members of the cook's household who have a public profile. A tag appears only after acceptance. Declining hides it from every viewer. Leaving the household removes it: the worker handles `household.member_left`, and reads filter it as well (T29).
- **Visibility:** a post is visible to its author and to trust & safety. Anyone else sees it only when it is active, under no hold, not blocked, and either the viewer follows the author or it is public from a public account. Someone tagged in a post can also see it.
- **Writes need a public profile:** posting, commenting, reacting, following and tier ≥ 1 recipes return 403 `public_profile_required` without one, so household users are never discoverable (D-179).
- **Counters:** the worker recomputes them from source rows when it handles the outbox event, and an hourly reconciliation corrects any drift (D-164).
- **Deletion (gap 15, D-178):** see `social/deletion.py`. It runs at the start of the account-deletion job: posts move to `deleted`, comments become tombstones, reactions, follows, requests, blocks, mutes and tags are deleted, user recipes are withdrawn and detached from the household, media becomes private, the profile is deleted and its handle held, and the user is removed from notification actor lists. A counter recount job is queued. Moderation evidence is kept. `social.purge_deleted` hard-deletes after 30 days.

## Acceptance → tests

| Acceptance | Test |
| --- | --- |
| Switches off: 404 `feature_disabled`; posting switch separate | `test_social_profiles.py::test_switch_off_means_feature_disabled_404` |
| T30: `Chef_Anna`/`chef_anna` can't both exist; reserved and confusable names get a neutral message | `test_social_profiles.py::test_t30_handles_are_case_insensitive_unique_and_reserved_names_are_neutral` |
| Handle change ≤ 1 per 30 days; old handle held 14 days | `test_social_profiles.py::test_handle_changes_once_per_30_days_and_old_handle_is_held` |
| Private accounts and follow requests | `test_social_profiles.py::test_private_account_needs_approved_follow_request` |
| Users without a profile are not discoverable | `test_social_profiles.py::test_household_users_without_a_profile_are_not_discoverable` |
| Block removes follows both ways; mutes are invisible | `test_social_profiles.py::test_block_removes_follows_both_ways_and_hides_the_profile`, `::test_mute_is_one_way_and_invisible` |
| Verification is staff-only and audited | `test_social_profiles.py::test_verification_is_staff_only` |
| Attestation enforced on following, posting and commenting | `test_social_profiles.py::test_attestation_enforced_on_following`, `test_social_posts.py::test_posting_requires_attestation_when_enforced` |
| T27: no nutrient fields on any public endpoint with `show_macros=false` | `test_social_posts.py::test_t27_no_nutrient_fields_anywhere_unless_the_author_opts_in` |
| T28: a removed member can't post the household's cooks (403) | `test_social_posts.py::test_t28_removed_member_cannot_post_the_households_cooks` |
| T29: decline or leave removes the tag for every viewer | `test_social_posts.py::test_t29_tags_need_acceptance_and_vanish_when_declined_or_member_leaves` |
| T36: no intake, targets or weight on any public surface | `test_social_posts.py::test_t36_public_surfaces_never_return_intake_targets_or_weight` |
| Media must be your own published photos (422) | `test_social_posts.py::test_media_must_be_your_own_published_photos` |
| One reaction per person; counters only from the worker | `test_social_posts.py::test_one_reaction_per_person_and_counters_come_from_the_worker` |
| One-level threads; tombstones | `test_social_posts.py::test_comments_thread_one_level_and_deletion_leaves_a_tombstone` |
| Report, block and mute on every surface (FR-13, Apple 1.2) | `test_social_posts.py::test_report_block_and_mute_work_on_every_surface` |
| Visibility change and delete apply immediately | `test_social_posts.py::test_post_visibility_and_deletion_apply_immediately` |
| T39: deleted account gone from every public surface; counters correct | `test_social_deletion.py::test_t39_deleted_account_disappears_from_every_public_surface` |
| Hard delete after 30 days | `test_social_deletion.py::test_purge_hard_deletes_after_30_days` |

## Known gaps

- The media pipeline (quarantine, re-encode, CSAM scan) is E14-T01. Until it exists, nothing can reach `published` without staff, so photo posts can't be created in practice.
- Store age-rating questionnaires (E12-T05) are a manual task.
- Household members are not yet suggested as follows (gap 23 suggestions).
- No mobile UI. The TypeScript client has not been regenerated (`make generate-client`).
