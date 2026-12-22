# API contract summary: Social Circle release 1

The source of truth is the generated OpenAPI (`packages/api-client/openapi.json`). All routes need a signed-in user with a public profile. Writes need attestation (where enforced), the social write rate limit and an `Idempotency-Key` on create and RSVP. A disabled switch returns 404 `feature_disabled`.

## Posts (switches: `social.enabled` + `social.posting.enabled`; circle audience also needs `social.circles.enabled`)

`POST /v1/posts` (extended body)
```
kind: "cook" | "food_update" | "photo" | "cooking_tonight" | "cooking_week"   (default "cook" when cook_event_id set, "food_update" when null; kept compatible)
cook_event_id?: uuid | null
caption?: string ≤500
visibility: "followers" | "public" | "circle"   (default "followers")
circle_id?: uuid          (required iff visibility = "circle")
media_ids: uuid[] ≤4      (photo: ≥1)
dishes?: [{label: string 1..80, recipe_id?: uuid}] 1..12   (cooking kinds only)
keep_on_profile?: bool    (cooking kinds only; default false)
show_macros, tag_user_ids  (cook only)
```
Errors: `422 invalid_kind_fields`, `422 photo_required`, `422 dishes_required`, `403 not_circle_member`, plus the existing errors.

`PostOut` adds `kind`, `audience` (`followers|public|circle`), `circle` (`{id, name}|null`), `dishes`, `expires_at`.

`GET /v1/circles/{id}/feed?cursor=&limit=` returns `FeedOut` for circle posts (members only).

## Circles (switches: `social.enabled` + `social.circles.enabled`)

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/v1/circles` | `{name, description?}` → `CircleOut` (caller becomes owner) |
| GET | `/v1/circles` | my circles + pending invites |
| GET | `/v1/circles/{id}` | `CircleOut` with `my_role`, `member_count` |
| PATCH | `/v1/circles/{id}` | owner/admin: name, description |
| DELETE | `/v1/circles/{id}` | owner: soft delete |
| GET | `/v1/circles/{id}/members` | active members (blocked people hidden) |
| POST | `/v1/circles/{id}/members` | owner/admin: `{user_ids[]}`; each must follow the inviter → `invited` |
| POST | `/v1/circles/{id}/join` | accept my invitation |
| DELETE | `/v1/circles/{id}/members/{user_id}` | leave (self), decline, or remove (owner/admin; admins can't remove the owner or other admins) |
| PATCH | `/v1/circles/{id}/members/{user_id}` | owner: `{role: admin|member}` |
| POST | `/v1/circles/{id}/links` | owner/admin → `{token, url, expires_at}` (token shown once) |

## Invite links (switch depends on the target)

| POST | `/v1/invites/redeem` | `{token}` → `{target_kind, target_id}`; joins the circle (active) or adds a `link` guest; neutral 404 `invite_invalid` |
| DELETE | `/v1/invites/{id}` | creator revokes |

## Gatherings (switches: `social.enabled` + `social.gatherings.enabled`)

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/v1/gatherings` | `{kind, title, details?, starts_at, ends_at?, neighbourhood, address, guest_limit?, circle_id?, invite_user_ids?, slots?: [{course, label}]}` |
| GET | `/v1/gatherings` | upcoming that I host or am invited to |
| GET | `/v1/gatherings/{id}` | `GatheringOut`: `address` only for host/accepted; `my_guest`; `counts`; `slots`; `guests` (host sees all; accepted guests see accepted) |
| PATCH | `/v1/gatherings/{id}` | host: title, details, time, neighbourhood, address, limit; notifies guests |
| POST | `/v1/gatherings/{id}/cancel` | host |
| POST | `/v1/gatherings/{id}/invites` | host: `{user_ids[]}` (followers of the host) |
| POST | `/v1/gatherings/{id}/links` | host → link token |
| PUT | `/v1/gatherings/{id}/rsvp` | `{rsvp: going|maybe|declined}` → `my_guest` (accepted / pending / waitlisted) |
| POST | `/v1/gatherings/{id}/guests/{user_id}/approve` | host |
| DELETE | `/v1/gatherings/{id}/guests/{user_id}` | host removes (or guest leaves) |
| PUT | `/v1/gatherings/{id}/dietary-note` | `{note}`; `DELETE` removes |
| GET | `/v1/gatherings/{id}/dietary-notes` | host only |
| POST | `/v1/gatherings/{id}/slots` | host adds `{course, label}` |
| POST | `/v1/gatherings/{id}/slots/{slot_id}/claim` | `{recipe_id?}`; `409 slot_taken`, `409 already_claimed` |
| DELETE | `/v1/gatherings/{id}/slots/{slot_id}/claim` | unclaim own (host may clear any) |

The gathering chat is `GatheringOut.conversation_id`, used through the existing `/v1/chat/conversations/{id}/messages` routes when `chat.enabled`.
