# Tasks: Social Circle (release 1: Share, Circles, Gatherings)

**Input**: [plan.md](plan.md), [spec.md](spec.md), [data-model.md](data-model.md), [contracts/api.md](contracts/api.md), [research.md](research.md), [checklists/security.md](checklists/security.md)
**Tests**: required (constitution VII). Every PRD test T53–T59 maps to a pytest on real Postgres.
**Release scope**: US1–US3. US4–US6 (discovery, reel import, pop-ups) are deferred (spec Clarifications).

Defaults settled for the security checklist gaps (logged as decisions at implementation):
- Guest list: the host sees all guests. Accepted guests see accepted guests. Others see counts only (CHK004).
- Neighbourhood: free text, 1–60 characters. Text that looks like a street address (a number followed by a word) is refused (CHK007).
- Food updates stay followers-only. Photo and cooking kinds may be public (CHK012).
- Past circle posts stay in the circle when the author leaves; the author can still delete them (CHK014).
- Deleting a circle keeps existing gathering guest rows but removes visibility based on circle membership (CHK015).
- Cancelling a gathering deletes the address and dietary notes immediately, ends the chat and notifies guests (CHK017).
- Account deletion cascades guest rows, notes and slot claims; hosted gatherings are deleted (CHK018).
- Dietary notes are purged together with the address (CHK020).
- Addresses, notes and tokens are never logged or sent to analytics (CHK022).
- Circle and gathering writes use the same attestation dependency as posting (CHK023).

## Phase 1: Setup

- [X] T001 Add switches `social.circles.enabled` and `social.gatherings.enabled` (default False) to `DEFAULTS` in services/api/src/cookcircle_api/common/switches.py, and the constants `CIRCLES` and `GATHERINGS` plus the dependencies `CirclesOn` and `GatheringsOn` in services/api/src/cookcircle_api/social/common.py

## Phase 2: Foundational (blocks all stories)

- [X] T002 Write migration services/api/migrations/versions/0017_social_circle.py (revision "0017", down "0016"). Additive only:
  - `public_activities`: add `kind` text not null default 'cook' (check in cook, food_update, photo, cooking_tonight, cooking_week; backfill `food_update` where `is_food_update`), `circle_id` uuid null, `expires_at` timestamptz null. Replace the visibility check with ('followers','public','circle'), add `circle_id is not null = (visibility = 'circle')`, `expires_at is null or kind in ('cooking_tonight','cooking_week')`, and `kind not in ('photo','cooking_tonight','cooking_week') or (household_id is null and cook_event_id is null and recipe_version_id is null and macro_snapshot is null and not show_macros)`
  - New tables `activity_dishes`, `circles`, `circle_members`, `social_invites`, `gatherings`, `gathering_guests`, `gathering_addresses`, `gathering_dietary_notes`, `gathering_dish_slots`, with the columns and checks quoted in data-model.md (name 1..60, description ≤ 280, member_cap 2..150 default 150, title 1..80, details ≤ 1000, neighbourhood 1..60, guest_limit 1..50, address 1..200, note 1..280, slot label 1..60, dish label 1..80, position 0..11)
  - Partial unique indexes: one owner per circle; (`gathering_id`, `claimed_by`) where `claimed_by` is not null
  - Functions: `app.is_circle_member(uuid)`, `app.circle_role(uuid)`, `app.is_gathering_host(uuid)`, `app.gathering_guest_status(uuid)` (security definer, stable), `app.redeem_social_invite(text)` (security definer, returns target_kind and target_id, single use, refuses blocked/expired/revoked)
  - RLS policies on every new table as in data-model.md; replace `activities_read` and `activities_insert`
  - Extend `guard_activity_update` to freeze `kind`, `circle_id` and `is_food_update`
  - Conversations kind check adds 'gathering'; notifications and preference kind checks add 'circle' and 'gathering'
  - Downgrade drops everything in reverse
- [X] T003 [P] Add SQLAlchemy models for the new tables and columns in services/api/src/cookcircle_api/social/models.py; extend `Conversation` kind and the notification `KINDS`/`PREF_KINDS` in services/api/src/cookcircle_api/chat/models.py and services/api/src/cookcircle_api/notifications/models.py
- [X] T004 [P] Add test helpers `circle(...)`, `gathering(...)` and `set_circle_switches(...)` in services/api/tests/social_helpers.py

## Phase 3: User Story 1 — Share with the right people (P1) 🎯 MVP

**Goal**: photo and cooking-card posts with Circle / Friends / Public audience, preview-before-share and expiry.
**Independent test**: a follower sees a Friends card, a non-follower doesn't, removed dishes never appear, and expired cards vanish.

- [X] T005 [US1] Write services/api/tests/test_social_share.py with `test_t53_cards_show_only_confirmed_dishes_and_expire_unless_kept`, `test_t54_default_audience_is_followers_and_circle_posts_are_members_only`, `test_t55_new_post_kinds_never_carry_private_data`, `test_photo_needs_a_published_photo`, `test_food_update_cannot_be_public`, `test_kind_and_circle_are_frozen_after_posting` (owner_sql update raises), `test_following_feed_excludes_circle_posts`
- [X] T006 [US1] Extend `PostIn` and `PostOut` in services/api/src/cookcircle_api/social/schemas.py: `kind`, `visibility` adds "circle", `circle_id`, `dishes` (1..12 of {label 1..80, recipe_id?}), `keep_on_profile`; `PostOut` adds `kind`, `audience`, `circle`, `dishes`, `expires_at`
- [X] T007 [US1] Implement kind rules, circle membership checks (needs `social.circles.enabled`), dish validation (recipe must be viewable), and `expires_at` (24 h / 7 d unless kept) in `_create`; refuse kind and audience changes in `update_post`. File: services/api/src/cookcircle_api/social/posts.py
- [X] T008 [US1] Return kind, audience, circle name and dishes from `load_posts` in services/api/src/cookcircle_api/social/service.py; add `a.visibility <> 'circle'` to `FOLLOWING_SQL` in services/api/src/cookcircle_api/social/feed.py
- [X] T009 [P] [US1] Pure model apps/mobile/src/features/cooking-card.ts (suggestions from plan or pick, remove/add/edit dish, max 12, payload builder) with tests in apps/mobile/src/features/__tests__/cooking-card.test.ts
- [X] T010 [P] [US1] Audience picker apps/mobile/src/features/audience-picker.tsx: three large options (Circle with a circle chooser, Friends default, Public), one-line explanations, accessibility labels
- [X] T011 [US1] Share hub apps/mobile/src/app/share.tsx (four big labelled choices; Gathering and Import entries are shown only when their switches are on), and extend apps/mobile/src/app/community/compose.tsx with `kind` = photo | cooking_tonight | cooking_week: one question per step, then audience, then preview, then Share — Done as app/share/index.tsx (hub) + app/share/cooking.tsx (cooking cards); compose gained the photo kind and the audience picker with a who-sees-it preview. Import-reel entry deferred with E19-T07.
- [X] T012 [US1] Show kind pill, dish list, circle name and "Leaves feeds in N h" on apps/mobile/src/features/post-card.tsx; update apps/mobile/src/features/community-types.ts; put a Share button on the Community tab header apps/mobile/src/app/(tabs)/community.tsx
- [X] T013 [P] [US1] en-CA and fr-CA strings for share, audience and cooking cards in apps/mobile/src/i18n/en-CA.json and apps/mobile/src/i18n/fr-CA.json

## Phase 4: User Story 2 — Circles (P1)

**Goal**: private circles, invites from Friends and by link, circle feed, leave and remove.
**Independent test**: removal revokes access immediately; links are single use and refused for blocked redeemers.

- [X] T014 [US2] Write services/api/tests/test_circles.py: `test_t56_leaving_or_removal_revokes_feed_post_and_gathering_access`, `test_t57_links_are_single_use_expire_and_refuse_blocked_users`, `test_invites_from_friends_need_acceptance`, `test_member_cap`, `test_admin_cannot_remove_owner`, `test_switch_off_is_feature_disabled`, `test_circle_names_hit_the_watch_list`
- [X] T015 [US2] Implement services/api/src/cookcircle_api/social/circles.py (routes in contracts/api.md §Circles, plus `GET /v1/circles/{id}/feed` with keyset cursor), and services/api/src/cookcircle_api/social/invites.py (create link, redeem, revoke; token = `secrets.token_urlsafe(32)` hashed with `crypto.digest(token, "social_invite")`, 7-day expiry, rate limit `social.invite`); register routers in services/api/src/cookcircle_api/main.py
- [X] T016 [US2] Outbox topic `social.circle_invited` and a notification handler (kind `circle`, neutral text) in services/api/src/cookcircle_api/notifications/inbox.py
- [X] T017 [P] [US2] Mobile data hooks apps/mobile/src/data/circles.ts (list, detail, members, feed, create, invite, link, join, leave, remove, role) — Done in apps/mobile/src/data/social-circle.ts (circles and gatherings together).
- [X] T018 [US2] Mobile screens apps/mobile/src/app/circles/index.tsx (my circles + invitations), new.tsx, [id]/index.tsx (feed + Share to circle), [id]/members.tsx (roles, remove, leave), [id]/invite.tsx (pick from Friends, create and share link via share sheet); apps/mobile/src/app/join/[token].tsx (redeem, kept through sign-in like `/invite/[token]`) — Members, roles and leave are on [id]/index.tsx rather than a separate members.tsx. /join/[token] asks signed-out users to sign in and reopen the link (token is not stored through sign-in).
- [X] T019 [P] [US2] en-CA and fr-CA strings for circles

## Phase 5: User Story 3 — Gatherings (P2)

**Goal**: potlucks, lunches and dinners with RSVP, approvals, waitlist, slots, private address and notes, and a chat thread.
**Independent test**: limit 2 with 3 Going → 2 accepted and 1 waitlisted; link guest pending; only accepted guests see the address.

- [X] T020 [US3] Write services/api/tests/test_gatherings.py: `test_t58_address_only_for_accepted_guests_and_link_guests_wait`, `test_t58_address_and_notes_purged_seven_days_after`, `test_t59_dietary_notes_are_host_only`, `test_t55_gathering_payloads_carry_no_private_data`, `test_waitlist_promotes_in_order`, `test_limit_never_exceeded_under_concurrent_rsvps`, `test_one_slot_per_guest_and_slot_race`, `test_cancel_deletes_address_and_notifies`, `test_neighbourhood_refuses_street_addresses`, `test_blocked_guest_cannot_be_accepted`, `test_gathering_chat_members_follow_acceptance`
- [X] T021 [US3] Implement services/api/src/cookcircle_api/social/gatherings.py (routes in contracts/api.md §Gatherings). Lock order: gathering row `FOR UPDATE`, then guest rows by user_id. Idempotency on create and RSVP. Promotion on freed places. Guest-list visibility per the CHK004 default — RSVP is a plain PUT without an Idempotency-Key (setting a reply is naturally repeatable); see D-253.
- [X] T022 [US3] Gathering chat: `ensure_gathering_conversation` and `sync_gathering_members` in services/api/src/cookcircle_api/chat/service.py (kind 'gathering'; created when the first guest is accepted and `chat.enabled` is on); filter messages between blocked members in the message list; exclude 'gathering' from direct and group create — Chat sync implemented in the database (`gathering_chat_sync`, called by the RSVP/approve/remove/promote functions) instead of chat/service.py; see D-255.
- [X] T023 [US3] Purge job `purge_gathering_addresses` (address and notes 7 days after `ends_at`, or `starts_at` + 6 h) in services/api/src/cookcircle_api/social/jobs.py, registered in services/api/src/cookcircle_api/worker.py
- [X] T024 [US3] Outbox topics `social.gathering_invited`, `social.gathering_changed`, `social.gathering_promoted`, `social.gathering_request` and handlers (kind `gathering`, never the address) in services/api/src/cookcircle_api/notifications/inbox.py
- [X] T025 [P] [US3] Pure model apps/mobile/src/features/gathering-model.ts (status labels, can-see-address, slot state, waitlist text, step-wise date/time) with tests in apps/mobile/src/features/__tests__/gathering-model.test.ts
- [X] T026 [P] [US3] Big stepper control apps/mobile/src/features/stepper.tsx (Today/Tomorrow chips, day −/+, time −/+ 15 min, accessibility adjustable role) — Today/Tomorrow shown as labels on the day stepper rather than separate chips.
- [X] T027 [P] [US3] Mobile data hooks apps/mobile/src/data/gatherings.ts — Merged into apps/mobile/src/data/social-circle.ts.
- [X] T028 [US3] Mobile screens apps/mobile/src/app/gatherings/index.tsx (upcoming), new.tsx (wizard: type → title → when → where → guests → dishes → preview), [id]/index.tsx (RSVP buttons, address or neighbourhood, slots with claim, dietary note, chat link, host tools), [id]/guests.tsx (host approvals, remove, waitlist, notes) — new.tsx is one scrolling form in that order rather than a paged wizard.
- [X] T029 [P] [US3] en-CA and fr-CA strings for gatherings

## Phase 6: Polish & cross-cutting

- [X] T030 `make generate-client`; commit packages/api-client
- [X] T031 Log decisions D-248 onward (R1–R11 and the checklist defaults) in docs/decisions.md; update E19-T01..T04 and T08 status in docs/task-list.md
- [X] T032 Privacy-reviewer pass on the full diff; fix blocking findings — B1–B3, N2, N3, N6, N7 fixed in migration 0018 and API (D-269); N1, N4, N5, N8, N9 deferred
- [X] T033 `make verify` green; report actual results
- [X] T034 Accessibility pass: every new interactive element has a role and label, 48 pt targets, no gesture-only actions (scripted audit as in E07-T06) — Audit: all new Pressables have role + label; all actions are buttons (no gesture-only paths); steppers use the adjustable role with button alternatives; touch targets use the shared TOUCH (48 pt) size.

## Dependencies

- T001 → T002 → T003/T004 → all stories
- US1 (T005–T013) and US2 (T014–T019) can run in parallel after Phase 2. US1's circle audience test needs US2's circle creation, so T005 circle cases run after T015
- US3 depends on US2 (circle invites and invite links) and on T022 chat helpers
- Polish runs last

## Parallel examples

- After T002: T003 ∥ T004
- US1: T009 ∥ T010 ∥ T013 while T006–T008 are built
- US3: T025 ∥ T026 ∥ T027 ∥ T029 while T021 is built

## Implementation strategy

MVP is US1. Each story is committed in small chunks (tests + API, client, mobile, strings), with `make verify` after each stage.
