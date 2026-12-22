# Data model: Social Circle release 1 (migration 0017)

All tables are in schema `app`, with RLS enabled and forced. `ME` = `app.current_user_id()`, `TS` = trust-and-safety staff.

## public_activities (extended)

| Column | Type | Rule |
| --- | --- | --- |
| `kind` | text, not null, default `'cook'` | `cook`, `food_update`, `photo`, `cooking_tonight`, `cooking_week`; backfilled `food_update` where `is_food_update` |
| `visibility` | text | adds `'circle'` |
| `circle_id` | uuid null → circles (on delete cascade) | not null **iff** `visibility = 'circle'` |
| `expires_at` | timestamptz null | cooking cards only; `created_at + 24 h` (tonight) or `+ 7 d` (week) unless kept |

Constraints:
- `kind = 'cook'` ⇔ `cook_event_id` was set at creation (it can become null when the cook is deleted, so the check is "`kind <> 'cook'` ⇒ no `household_id`, `recipe_version_id` or `macro_snapshot`")
- `kind = 'food_update'` ⇔ `is_food_update` (the D-241 constraint still applies)
- `kind in ('photo','cooking_tonight','cooking_week')` ⇒ no household, cook, recipe version or macros
- `expires_at is not null` ⇒ `kind in ('cooking_tonight','cooking_week')`
- `guard_activity_update` also freezes `kind`, `circle_id` and `is_food_update` (fixes privacy-review note 1 on spec 019)

`activities_read` (replaced): author, TS, or (active, not held, not blocked, `(expires_at is null or expires_at > now())`, and (circle: `app.is_circle_member(circle_id)`; otherwise the existing follower, tag or public rule)).

`activities_insert` (replaced): `author_id = ME` and (cook post with member access, **or** `cook_event_id is null and household_id is null`), and (not circle, or `app.is_circle_member(circle_id)`) (fixes privacy-review note 2).

## activity_dishes

| Column | Type | Rule |
| --- | --- | --- |
| `activity_id` | uuid → public_activities, cascade | PK part |
| `position` | smallint 0..11 | PK part |
| `label` | text 1..80 | user-confirmed text |
| `recipe_id` | uuid null → recipes (set null) | must be viewable by the author at write time |

RLS read: the parent post is visible. Write: the parent post is mine.

## circles

| Column | Type | Rule |
| --- | --- | --- |
| `id` | uuid PK | |
| `name` | text 1..60 | watch-list checked |
| `description` | text ≤ 280 null | |
| `owner_id` | uuid → profiles | |
| `member_cap` | int 2..150, default 150 | |
| `created_at` | timestamptz | |
| `deleted_at` | timestamptz null | soft delete; members lose access |

RLS read: active member (or invited) or TS. Insert: `owner_id = ME`. Update: owner or admin; only the owner changes `owner_id` or `deleted_at`.

## circle_members

| Column | Type | Rule |
| --- | --- | --- |
| `circle_id`, `user_id` | PK | |
| `role` | `owner` \| `admin` \| `member` | exactly one owner per circle (partial unique index) |
| `state` | `invited` \| `active` | `invited` rows come from friend invites; the invitee accepts or declines |
| `invited_by` | uuid null | |
| `joined_at` | timestamptz null | set on accept |

`app.is_circle_member(cid)` is a security definer: true when there is an `active` row for ME and the circle isn't deleted.
States: (none) → `invited` → `active` → (deleted on leave or removal). Declining deletes the row.

## social_invites (links)

| Column | Type | Rule |
| --- | --- | --- |
| `id` | uuid PK | |
| `target_kind` | `circle` \| `gathering` | |
| `target_id` | uuid | |
| `created_by` | uuid | |
| `token_hash` | text unique | |
| `expires_at` | timestamptz | default now + 7 d |
| `redeemed_by`, `redeemed_at`, `revoked_at` | null | single use |

RLS: the creator can read and revoke. Redemption happens through a security-definer function so a redeemer never reads other rows.

## gatherings

| Column | Type | Rule |
| --- | --- | --- |
| `id` | uuid PK | |
| `host_id` | uuid → profiles | |
| `kind` | `potluck` \| `lunch` \| `dinner` | (`popup` is reserved for a later release) |
| `title` | text 1..80 | watch-list checked |
| `details` | text ≤ 1000 null | |
| `starts_at` | timestamptz | must be in the future at create |
| `ends_at` | timestamptz null | > `starts_at` |
| `neighbourhood` | text 1..60 | shown to all invitees |
| `guest_limit` | int 1..50 null | null = 50 |
| `circle_id` | uuid null | optional: invites the circle |
| `status` | `scheduled` \| `cancelled` | |
| `conversation_id` | uuid null → conversations | |
| `address_purged_at` | timestamptz null | |
| `created_at`, `updated_at` | | |

RLS read: host, TS, has a guest row, or member of `circle_id`.

## gathering_guests

| Column | Type | Rule |
| --- | --- | --- |
| `gathering_id`, `user_id` | PK | |
| `source` | `direct` \| `circle` \| `link` | |
| `rsvp` | `invited` \| `going` \| `maybe` \| `declined` | |
| `status` | `none` \| `pending` \| `accepted` \| `waitlisted` | |
| `status_at` | timestamptz | waitlist order |

State machine on reply Going: `direct`/`circle` → `accepted` if there is a free place, else `waitlisted`; `link` → `pending`. Host approves `pending` → `accepted` or `waitlisted`. Reply Maybe, Declined or Remove → `none`, which frees a place and promotes the earliest `waitlisted` guest to `accepted`. The count of `accepted` guests never exceeds `guest_limit` (checked under the gathering row lock).

RLS read: the host, the guest themself, or any accepted guest (sees the accepted list). Writes happen only through the API with domain checks.

## gathering_addresses

`gathering_id` PK, `address` text 1..200. RLS read: host or `accepted` guest. Write: host. Deleted by the purge job.

## gathering_dietary_notes

`gathering_id`, `user_id` PK, `note` text 1..280. RLS read: `user_id = ME` or the gathering's host. Write: own row only, and only if you have a guest row.

## gathering_dish_slots

| Column | Type | Rule |
| --- | --- | --- |
| `id` | uuid PK | |
| `gathering_id` | uuid | |
| `position` | smallint | |
| `course` | `main` \| `side` \| `dessert` \| `drinks` \| `other` | |
| `label` | text 1..60 | |
| `claimed_by` | uuid null | partial unique (`gathering_id`, `claimed_by`): one slot per guest |
| `recipe_id` | uuid null | viewable recipe |

Claiming is a conditional update (`where claimed_by is null`), so exactly one claimant wins.

## conversations (extended)

`kind` adds `'gathering'`. `gathering` conversations are excluded from the direct and group creation paths. Members are synced by `app.sync_gathering_members(gathering_id)` (security definer).

## notifications (extended)

`kind` adds `circle` and `gathering`. Preference kinds are the same.
