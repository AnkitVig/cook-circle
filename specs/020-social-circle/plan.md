# Implementation Plan: Social Circle (release 1: Share, Circles, Gatherings)

**Branch**: `020-social-circle` | **Date**: 2026-12-21 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `specs/020-social-circle/spec.md`

## Summary

This release builds User Stories 1–3 of the Social Circle (PRD Part 2, FR-14 to FR-16; D-242 to D-244):

1. **Share and audience**: one Share entry with four choices; new post kinds `photo`, `cooking_tonight` and `cooking_week`; an audience of circle, Friends (`followers`) or Public; expiring cooking cards.
2. **Circles**: private groups with roles, invite-by-friend and single-use invite links, a circle feed, and leave and remove.
3. **Gatherings**: potluck, lunch and dinner with RSVP, waitlist, guest acceptance rules, who-brings-what slots, host-only dietary notes, address release to accepted guests only, address purge after 7 days, and a gathering chat thread.

Technical approach: one additive migration (`0017_social_circle`) with RLS on every new table, plus a replacement `activities_read` policy that understands circle audience and expiry. Two new API modules, `social/circles.py` and `social/gatherings.py`, are added and `social/posts.py` is extended. Every new route is behind a default-off switch. Mobile adds the Share screen, an audience picker, cooking-card composer, circle screens and gathering screens, reusing the UI kit. Discovery feed, reel import and pop-ups (Stories 4–6) are deferred.

## Technical Context

**Language/Version**: Python 3.13 (API, worker), TypeScript 5 on Expo SDK 57 / React Native 0.86 (mobile)
**Primary Dependencies**: FastAPI, SQLAlchemy 2 (async), Alembic, Pydantic 2; Expo Router, TanStack Query, react-i18next. **No new dependencies.** Date and time use stepper controls instead of a native picker.
**Storage**: PostgreSQL (Supabase), schema `app`, RLS for user traffic (`cookcircle_api` role, no BYPASSRLS)
**Testing**: pytest on real Postgres (testcontainers) for API, RLS and concurrency; Jest for mobile models; `make verify`
**Target Platform**: iOS and Android (Expo), Linux containers for the API
**Project Type**: mobile app + API (monorepo)
**Performance Goals**: circle feed and gathering detail p95 < 300 ms at pilot scale (§15), with keyset pagination for feeds
**Constraints**: constitution I–XI; default-off switches; no intake, target or pantry data on any social surface (T36/T55); fr-CA strings complete
**Scale/Scope**: pilot (≤ 10k users). Circles ≤ 150 members; gatherings ≤ 50 guests; 3 new mobile flows (≈ 12 screens)

## Constitution Check

*GATE: must pass before Phase 0 research. Re-checked after Phase 1 design.*

| Principle | How this plan complies | Status |
| --- | --- | --- |
| I. Separate events | Cooking cards are a plan statement only: the post never creates intake or cook events, and the copy never says "ate" | ✅ |
| II. Privacy scopes | Posts store only author-confirmed text and dish labels. Dietary notes are typed per gathering, never read from targets, and visible to the host only (RLS). Exact addresses go to accepted guests only (separate RLS table) and are purged after 7 days | ✅ |
| III. Truthful data | No nutrition shown on new post kinds | ✅ |
| IV. Deterministic safety | All permissions, limits and acceptance rules are computed in SQL and Python. No AI | ✅ |
| V. Shared mutations | RSVP, approval, slot claims, membership and invite redemption each run in one transaction with `FOR UPDATE` on the gathering or circle row in a fixed order (parent → child), idempotency keys on create and RSVP routes, and authorization checks | ✅ |
| VI. Contracts | OpenAPI → `make generate-client`. Migration is additive (`kind` column backfilled; `is_food_update` kept) | ✅ |
| VII. Evidence | T53–T59 mapped to pytest names in [quickstart.md](quickstart.md); RLS tested on real Postgres | ✅ |
| VIII. Inclusive and humane | One question per step, word labels, 48 pt targets, steppers instead of fiddly pickers, button for every gesture, screen-reader labels | ✅ |
| IX. Scope discipline | Only E19-T01..T04 and T08 (scheduled in the task list). No new infrastructure | ✅ |
| X. Content rights | Photos go through the existing media scan; dish recipes are links to viewable recipes only | ✅ |
| XI. Secure by default | Invite tokens are random 32-byte values stored as hashes, single use, expiring; rate limits on social writes and invites; report, block and mute on new surfaces | ✅ |

No violations, so Complexity Tracking is empty.

## Project Structure

### Documentation (this feature)

```text
specs/020-social-circle/
├── spec.md
├── plan.md              # this file
├── research.md          # Phase 0 decisions
├── data-model.md        # Phase 1 tables, rules, state machines
├── quickstart.md        # validation scenarios and test map
├── contracts/api.md     # REST contract summary (source of truth: generated OpenAPI)
├── checklists/
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
services/api/
├── migrations/versions/0017_social_circle.py      # new tables, RLS, policy replacement, guards
├── src/cookcircle_api/social/
│   ├── models.py          # + Circle, CircleMember, SocialInvite, ActivityDish, Gathering*, columns on PublicActivity
│   ├── schemas.py         # + post kinds/audience, circle and gathering schemas
│   ├── posts.py           # + photo/cooking kinds, circle audience, expiry, keep-on-profile
│   ├── feed.py            # following feed excludes circle posts and expired cards
│   ├── service.py         # load_posts returns kind, audience, dishes, expires_at
│   ├── circles.py         # NEW: circles, members, invites, circle feed
│   ├── gatherings.py      # NEW: gatherings, RSVP, approvals, slots, notes, address, thread
│   ├── invites.py         # NEW: shared single-use link tokens (circle/gathering), redeem
│   └── jobs.py            # + address purge job
├── src/cookcircle_api/chat/service.py               # + gathering conversation sync helpers
├── src/cookcircle_api/notifications/inbox.py        # + circle/gathering notification summaries
├── src/cookcircle_api/common/switches.py            # + social.circles.enabled, social.gatherings.enabled
└── tests/
    ├── test_social_share.py       # T53, T54, T55, expiry
    ├── test_circles.py            # T56, T57
    └── test_gatherings.py         # T58, T59, waitlist, slot race, acceptance rules

apps/mobile/src/
├── app/share.tsx                  # NEW: Share hub (4 big choices)
├── app/community/compose.tsx      # + photo/cooking kinds, audience step, preview
├── app/circles/                   # NEW: index, new, [id]/index, [id]/members, [id]/invite
├── app/gatherings/                # NEW: index, new, [id]/index, [id]/guests
├── app/join/[token].tsx           # NEW: redeem circle/gathering link
├── features/audience-picker.tsx   # NEW
├── features/cooking-card.ts       # NEW: pure model for suggestions + edits (Jest)
├── features/gathering-model.ts    # NEW: pure RSVP/slot/address display rules (Jest)
├── features/stepper.tsx           # NEW: big +/- date and time stepper
├── data/circles.ts, data/gatherings.ts   # NEW TanStack Query hooks
└── i18n/en-CA.json, fr-CA.json
packages/api-client/               # regenerated only
```

**Structure Decision**: existing monorepo layout. New backend code lives in the `social` module, which owns the tables (§10 logical modules). Chat is touched only through a small exported helper.

## Complexity Tracking

None.
