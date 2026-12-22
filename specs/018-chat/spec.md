# 018 · Friend chat (E18)

**Status:** API built and tested behind `chat.enabled` (default off; D-090). E18-T01 to T06 are built; they still need mobile UI, a staging Realtime check and the privacy-policy wording ("no end-to-end encryption in v1").
**PRD:** gap 22, gap 25, gap 15 (DMs), FR-13. **Constitution:** II (private data is visible only to its participants), XI (report, block, attestation; staff access audited).
**Decisions used:** D-024, D-070, D-071, D-091, D-094, D-168, D-172. **Decisions made:** D-190 to D-199.

## Scope

Direct messages and small groups, stored in Postgres and delivered through Supabase Realtime private broadcast channels in the same region, so no new processor handles private messages (D-070). Out of scope: end-to-end encryption, message requests from strangers, adding people to an existing group, voice and video, and links rendered as anything but plain text.

## Data (migration `0014_chat.py`, revision 0014 → 0011)

| Table | Notes |
| --- | --- |
| `conversations` | `kind` direct\|group, `title` (groups only, 60 characters or fewer), `direct_key` (sorted user pair, unique: one DM per pair), `created_by`, `last_message_at` (set by a trigger), `ended_at` (a block or account deletion ends a DM) |
| `conversation_members` | `role` owner\|member, `joined_at`, `left_at`, `last_read_message_id`, `muted` |
| `messages` | `sender_id` (null after account deletion → "Deleted user"), `body` of 2000 characters or fewer, `media_asset_id` (the sender's own private, clean asset), `edited_at`, `deleted_at` (tombstone). A guard trigger allows edits for 15 minutes, and only to the sender's own text. |
| `message_reports` | reporter, reason, details, `case_id` |

**RLS:** conversations, members and messages are readable only by **active members** (`app.is_conversation_member`). Nobody else can read them, staff included. Sending needs `app.can_send`: an active member, the conversation hasn't ended, and in a DM the other person hasn't left and no block exists either way. Adding a member needs `app.can_chat_with`. Staff remove a message only through `app.moderate_message(id)`, which requires `trust_safety` and never returns content.

## Eligibility (D-071, D-192)

| Situation | DM | Group |
| --- | --- | --- |
| Mutual follows | ✅ | ✅ (up to 10 people including you) |
| Same active household (no profile needed) | ✅ | ❌ |
| One-way follow or stranger | ❌ 403 `not_eligible` (no message requests in v1) | ❌ |
| Blocked either way | ❌ (an existing DM ends for both) | ❌ to create |

Creating or opening a DM twice returns the same thread. A DM that ended reopens if the two people are eligible again.

## API (`/v1/chat`, every route 404 `feature_disabled` while the switch is off)

| Endpoint | Behaviour |
| --- | --- |
| `POST /conversations` | `{kind, member_ids, title?}`. Attested. Idempotency-Key required. |
| `GET /conversations`, `GET /conversations/{id}` | Members, a last-message preview (text only for members; "Message deleted" or "Photo" otherwise), unread count, muted, ended, can_send |
| `GET /conversations/{id}/messages?cursor=` | Newest first, keyset on `(created_at, id)` |
| `POST /conversations/{id}/messages` | `{body?, media_id?}`. Attested. Idempotency-Key required. The stored replay keeps only the id and re-reads the message under RLS. Rate limits: `chat.message` (40/min), plus `chat.first_message` (10/h) for the first message you send in any conversation. |
| `PATCH /messages/{id}`, `DELETE /messages/{id}` | Edit your own message within 15 minutes (409 `edit_window_closed` after that). Delete leaves a "Message deleted" tombstone. |
| `POST /conversations/{id}/read` | Read receipt (`last_read_message_id`). Broadcasts `read`. |
| `PUT /conversations/{id}/mute`, `POST /conversations/{id}/leave` | You can leave a group but not a DM (block instead) |
| `POST /messages/{id}/report` | Rate limit `report`. Opens or escalates a moderation case whose evidence is the message plus up to 10 surrounding messages (D-193). `POST /v1/reports` with `target_type: message` takes the same path. |
| `GET /messages/{id}/attachment/{size}` | Private WebP variant, members only. Never a public URL. |
| `GET /v1/admin/chat/scale` | Admin, aal2: the gap 25 metric (below) |

## Realtime delivery (D-190, D-191): client subscription contract

1. The app signs in with Supabase Auth and calls `supabase.realtime.setAuth(accessToken)`.
2. For each conversation it shows, it subscribes to **topic `chat:<conversation_id>`** with `config: { private: true }` and listens for `broadcast` events. It never sends on the channel.
3. Authorization: the migration adds a `realtime.messages` SELECT policy, `extension = 'broadcast' and chat_rt.can_receive(realtime.topic())`, only when the `realtime` schema exists. The function reads the JWT `sub` and allows only active members, so non-members' joins are rejected and members who leave or are blocked stop receiving.
4. Events: `message.created`, `message.updated` and `message.deleted` carry `{conversation_id, message_id}`; `read` carries `{conversation_id, user_id, message_id}`. **No message text or names are sent through Realtime.** The client fetches `GET /v1/chat/conversations/{id}/messages` (or the single message) under RLS.
5. Ordering and reconnects: messages are ordered by `(created_at, id)`. After a reconnect the client refetches from its newest known message. Broadcasts are hints only, and the API is the source of truth.
6. Server side: the API queues a `chat.broadcast` job in the message's transaction. The worker sends it after commit to `POST {SUPABASE_URL}/realtime/v1/api/broadcast` with the server secret. With no secret configured the job does nothing (D-091). No network call happens while the request holds locks.

## Notifications and push (D-195)

The worker handles the outbox event `chat.message_created` and notifies every active, unmuted member except the sender. It sends kind `message` with group key `message:conversation:<id>`, so a burst within 15 minutes is one row and one push. The rules built in 015 apply: blocks and mutes are silent, at most 5 social pushes a day, and quiet hours defer the push. The push text is **"New message from <display name>"** with no message body. The preview is opt-in: `PUT /v1/notifications/preferences [{kind: "message_preview", channel: "push", enabled: true}]` adds the first 80 characters, read when the push is sent, never stored in the notification.

## Retention and deletion (D-196, D-197)

- `chat.retention` (daily) hard-deletes messages older than 12 months, then conversations with nothing left. Reports and moderation evidence are kept (D-168).
- Account deletion (`social/deletion.py`) empties the person's messages (no text or attachment; tombstoned), clears `sender_id` so they show as "Deleted user", sets `left_at` on their memberships and ends their DMs.

## Scale trigger (gap 25, D-198)

The metric `chat.realtime.estimated_peak_connections` is a conservative estimate: distinct active members of conversations with a message in the last 24 hours. It is compared with `CHAT_REALTIME_CONNECTION_LIMIT` (default 500). The hourly job `chat.scale_check` logs the alertable event `chat.scale_trigger` at 80% utilisation; observability pages on it. `GET /v1/admin/chat/scale` shows the same numbers. The counts come from the admin- and worker-only `app.chat_scale_counts()`, which never touches content. The documented response is to upgrade the Realtime plan first and then evaluate a managed chat provider (gap 25 table).

## Acceptance → tests (`tests/test_chat.py`)

| Acceptance | Test |
| --- | --- |
| Switch off → 404 `feature_disabled` | `test_switch_off_is_feature_disabled` |
| Eligibility matrix: mutual, one-way, stranger, household, blocked either way | `test_eligibility_matrix` |
| Groups: mutual follows only, at most 10; leaving | `test_groups_are_mutual_follows_and_at_most_ten` |
| Non-members (including staff) can't read via API or RLS | `test_non_members_cannot_read_through_api_or_rls` |
| Edit window, tombstones, validation, read receipts | `test_send_edit_delete_and_tombstones` |
| A block ends the DM for both | `test_block_ends_the_dm_for_both` |
| Report snapshot: the message plus 10 around it; staff see only the snapshot; removal | `test_report_copies_the_message_and_ten_around_it_into_a_case` |
| Push names the sender without the body; opt-in preview; mute | `test_push_says_who_but_not_what_unless_opted_in` |
| Broadcast after commit, ids only; no-op without a secret (mocked HTTP) | `test_realtime_broadcast_after_commit_ids_only` |
| Realtime authorization function | `test_realtime_channel_authorization_function` |
| Attachments private and member-only | `test_attachments_are_private_and_member_only` |
| Attestation enforced; stricter first-message limit | `test_attestation_and_first_message_limit` |
| 12-month retention | `test_retention_deletes_messages_after_12_months` |
| Account deletion → "Deleted user", content removed, DM ended | `test_account_deletion_shows_deleted_user_and_removes_content` |
| Gap 25 metric and alert; counts admin-only | `test_scale_trigger_metric` |

## Known gaps

- Groups can't add members after creation, and ownership isn't transferred when the owner leaves.
- The Realtime policy is unverified against a live Supabase project (plain-Postgres CI can't load the `realtime` schema). Check it on staging.
- The privacy policy needs to state "no end-to-end encryption in v1"; this needs counsel and product sign-off.
- No mobile UI. The TypeScript client has not been regenerated.

## Privacy-review hardening (migration `0015_chat_hardening.py`, D-210 to D-219)

These changes supersede the matching statements above.

- **Attachments (D-210):** an attachment must be the sender's own `purpose = 'chat'` asset, `private` and `clean`, with a real CSAM check (`variants.scan.csam_checked = true`) and a classifier `pass`. The media pipeline now records both facts. An image that is "clean" only because no CSAM provider is configured, or that the classifier sent to review, can't be shared. Receipts and other purposes are refused in the API and again in `app.chat_attachment`.
- **Push previews (D-211):** the worker reads the text only if, at send time, the recipient is still an active member, the conversation hasn't ended, the message isn't hidden or deleted, and no block exists between sender and recipient. Otherwise the push says only "New message from …".
- **Idempotency (D-215):** `createConversation` and `sendMessage` store only `{"id"}` and rebuild the response under RLS. No names or previews are kept in `idempotency_keys`.
- **Blocks in groups (D-213):**
  - A group can't be created if any pair of its members is blocked.
  - After a block, member reads hide each person's messages from the other (RLS on `messages`).
  - Notifications and push previews between them are suppressed.
  - The group itself continues.
- **Edits (D-216):** editing calls `app.can_send`. The `messages_update` policy requires it for any change except a delete (tombstone). An ended DM sends no read-receipt broadcasts.
- **Attachment purge (D-212):** the chat photo row and its stored variants are deleted (`media.purge_objects`) when the sender deletes the message, when staff remove it, at 12-month retention, and on account deletion. Assets in state `blocked` (CSAM evidence) are never purged.
- **Urgent reports hide, never wipe (D-214):**
  - A `csam` or `self_harm` report sets `messages.hidden_at`, which hides the message from every member (RLS), and broadcasts `message.deleted`.
  - The case evidence records the `media_asset_id`.
  - For CSAM, the worker copies the stored variant and a manifest into the restricted bucket, blocks the asset and records the mandatory-report obligation (`trust_safety.csam_report_required`).
  - Content is cleared only by a human `remove`. `restore` unhides.
- **Protected columns (D-217):** invoker guard triggers apply to the API role only.
  - Members may change only their own `muted` and `last_read_message_id`, and may set `left_at` once (never back to null; never `role`).
  - Conversations may change only `title` (groups) and `last_message_at`.
  - `ended_at` changes only through `app.end_direct_conversation` (on block) and `app.reopen_direct_conversation`.
- **Member inserts (D-219):** a DM holds exactly two people. Group members must be mutual follows with active accounts. A group holds at most 10 active members. The person adding must still be an active member.
- **Staff and metrics (D-218):** moderation `TARGET_SQL` no longer reads messages, so staff see only the case snapshot. Staff `hide`, `remove` and `restore` go through `app.moderate_chat_message` and broadcast to clients. `app.chat_scale_counts()` admits only an MFA admin or the worker login.

## Evidence retention for chat snapshots (needs counsel)

A report copies the message and up to 10 neighbours into `moderation_cases.evidence`. That copy is outside the 12-month message retention on purpose, so a decision can be reviewed and appealed. **Proposed:** keep chat snapshots for 24 months after the case closes; keep CSAM evidence in the restricted store for as long as the mandatory-reporting runbook requires. Counsel and the trust & safety lead must confirm both periods before chat is enabled. No purge job exists for case evidence yet (D-212).
