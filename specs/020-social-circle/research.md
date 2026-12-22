# Research and decisions: Social Circle release 1

The Technical Context had no open NEEDS CLARIFICATION items. These are the design decisions taken while planning. Each becomes a decision-log entry (D-248 onward) at implementation time.

## R1. Friends = approved followers
- **Decision**: the existing `visibility = 'followers'` value is the "Friends" audience. Inviting "from Friends" means choosing among people who follow you (approved follow rows).
- **Rationale**: reuses the follow and follow-request model, its RLS and block handling. No parallel friends graph.
- **Alternatives**: mutual follows only (too narrow for elders who follow back rarely); a new friends table (duplicates follows).

## R2. Post kinds and audience
- **Decision**: add `kind` (`cook`, `food_update`, `photo`, `cooking_tonight`, `cooking_week`), backfilled from `is_food_update`. Add `visibility = 'circle'` with `circle_id`, `expires_at` and `keep_on_profile`. Dish lines go in a child table `activity_dishes`, not JSONB (§11 conventions limit JSONB).
- **Rationale**: additive and explicit; the database constraints mirror the API rules (constitution VI).
- **Rules**: `photo` needs at least 1 published media item. Cooking cards need 1–12 dishes and never carry a household, cook or macros. `food_update` keeps D-241's followers-only rule. Circle posts require current membership at write time.

## R3. Expiry is enforced in RLS
- **Decision**: the read policy hides a post from everyone except its author once `expires_at <= now()`. `keep_on_profile = true` stores `expires_at = null`.
- **Rationale**: one rule covers the feed, profile, search, comments and reactions without touching each query (T53 expiry). A cleanup job is not needed for correctness.

## R4. Circle posts stay out of the following feed
- **Decision**: circle posts appear only in `GET /v1/circles/{id}/feed`. The following feed adds `visibility <> 'circle'`.
- **Rationale**: keeps the context clear ("posted in Sunday Potluck Crew"), and RLS still guards direct reads.

## R5. Invite links
- **Decision**: one `social_invites` table for circle and gathering links: a 32-byte random token returned once, stored as `crypto.digest(token, "social_invite")`, single use, expiring after 7 days by default, revocable. Redemption is refused, with a neutral "This invite isn't valid" message, when the token is redeemed, expired or revoked, or when the redeemer and the creator are blocked either way. App link: `/join/{token}`.
- **Rationale**: the same pattern as household invites (gap 6), already reviewed.

## R6. Guest acceptance (clarification 1)
- **Decision**: guest `source` is `direct`, `circle` or `link`. When replying Going: `direct` and `circle` guests are accepted if a place is free, otherwise waitlisted. `link` guests become `pending` until the host approves; approval accepts them if a place is free, otherwise waitlists them. Freed places promote the earliest waitlisted guest automatically and notify them.
- **Concurrency**: every RSVP, approval and cancellation locks the gathering row `FOR UPDATE`, then the guest rows in user-id order (constitution V).

## R7. Address and dietary-note privacy
- **Decision**: the exact address lives in `gathering_addresses` (RLS: host or accepted guest). Dietary notes live in `gathering_dietary_notes` (RLS: the note's author or the gathering host). A worker job deletes the address 7 days after `ends_at`, or after `starts_at` plus 6 hours when there is no end time, and stamps `address_purged_at`.
- **Rationale**: row-level security can't hide one column, so separate tables make the rule unbypassable (T58, T59).

## R8. Gathering chat
- **Decision**: a new conversation kind `gathering`, linked one-to-one to the gathering and created when the first guest is accepted while `chat.enabled` is on. Its members are always the host plus accepted guests, synced by the gathering service. A guest who is blocked with the host can't be accepted. Messages between two guests who have blocked each other are filtered from each other's message list.
- **Rationale**: link guests aren't mutual follows, so the D-213 group rules don't fit. Acceptance into the gathering is the eligibility rule.
- **Alternative**: an announcements-only thread, rejected because the owner asked for event chat.

## R9. Notifications
- **Decision**: add notification kinds `circle` and `gathering`, written by the worker from new outbox topics: `social.circle_invited`, `social.gathering_invited`, `social.gathering_changed`, `social.gathering_promoted`, `social.gathering_request`. Text is neutral and never includes the address. The 5-per-day push cap applies.

## R10. Mobile date and time entry
- **Decision**: big stepper controls (day −/+, with Today and Tomorrow chips; time −/+ in 15-minute steps) instead of a native picker dependency.
- **Rationale**: no new native dependency; easier for older users and screen readers.

## R11. Switches
- **Decision**: `social.circles.enabled` and `social.gatherings.enabled`, both default off. They also require `social.enabled`. New post kinds use the existing `social.posting.enabled`. Circle-audience posts also need the circles switch.
