

## 14. Chat build (E18, Cycle 4 behind `chat.enabled`, 2026-10-15)

### D-190 — Realtime authorization: a member-only check on `chat:<conversation_id>` topics, policy applied only on Supabase
Accepted · 2026-10-15 · Architect · Chat · D-070
Decision:
- Clients subscribe to private broadcast topics `chat:<conversation_id>`.
- A `realtime.messages` SELECT policy (`extension = 'broadcast' and chat_rt.can_receive(realtime.topic())`) admits only active members, identified by the JWT `sub`.
- The check sits in its own schema, `chat_rt`, so the `authenticated` role never gets usage on `app`.
- Migration 0014 creates the policy only when `realtime.messages` exists, so plain Postgres CI still migrates. CI tests the function itself.
- Clients cannot send on the channel.
Revisit when: Realtime's authorization model changes, or a managed provider replaces it (D-198).

### D-191 — Broadcasts carry ids only and are sent after commit by the worker
Accepted · 2026-10-15 · Architect · Chat / Privacy · constitution V
Decision:
- The API queues a `chat.broadcast` job in the message's own transaction. The worker sends it after commit to the Realtime HTTP broadcast endpoint using the server secret.
- Events are `message.created`, `message.updated`, `message.deleted` and `read`, with ids only. Clients fetch text through the API under RLS, so message content never passes through the Realtime service's logs.
- Without a secret the job is a no-op (D-091).
Consequences: one extra API read per received message. That is acceptable at the gap 25 scale.

### D-192 — Eligibility lives in database functions shared by RLS and the API
Accepted · 2026-10-15 · Architect · Chat · D-071, gap 22
Decision:
- `app.can_chat_with` allows a DM between mutual follows or members of the same active household. A public profile isn't needed for household DMs.
- `app.is_mutual_follow` is required for every group member. Groups hold at most 10 people.
- No message requests.
- A block either way stops new conversations and closes an existing DM for both people (`ended_at`). The same DM reopens if they become eligible again.
- In a group, a block stops you creating new groups with that person but doesn't close the group.
- One DM per pair, enforced by a unique sorted-pair key.

### D-193 — Chat reports: snapshot of the message plus up to 10 neighbours, staff never read conversations
Accepted · 2026-10-15 · Trust & safety · Chat · D-071, D-168
Decision:
- A report copies the reported message and its nearest neighbours into the moderation case evidence: up to 10 others, preferring 5 before and 5 after.
- Each copied message keeps sender id, display name, text (null if deleted), an attachment flag and the time.
- The case opens through the same one-case-per-target function, with the same priorities. CSAM or self-harm hides the message at once.
- Staff can remove a message through `app.moderate_message`. They can't read the conversation, and the case preview stays empty.
- `POST /v1/reports` with `target_type: message` takes the same path.

### D-194 — Limits and attestation for chat
Accepted · 2026-10-15 · Architect · Chat · D-024, gap 22
Decision:
- Creating conversations and sending messages require attestation (enforced when `ATTESTATION_ENFORCE=true`).
- Rate limits: `chat.message` at 40 per minute per user. Each user's first message in a conversation also counts against `chat.first_message` (10 per hour), the stricter limit gap 22 asks for.
- Both create and send need an Idempotency-Key. A stored replay keeps only the message id and re-reads the message under RLS.

### D-195 — Chat push says who, not what, unless the person opts in
Accepted · 2026-10-15 · Architect · Notifications · D-071, D-172
Decision:
- Notification kind `message`, grouped per conversation within 15 minutes, with the same caps, quiet hours, blocks and mutes as social notifications.
- The push text is "New message from <display name>".
- A preview (first 80 characters) is added only when the recipient enables `message_preview`/`push`. The text is read when the push is sent and is never stored in `notifications`.
- Muted conversations don't notify.

### D-196 — Chat retention: 12 months, then hard deletion
Accepted · 2026-10-15 · Privacy · Chat · D-071
Decision:
- The daily `chat.retention` job deletes messages older than 12 months, then conversations with no messages left.
- Report rows and moderation case evidence follow the moderation retention exception (D-168).
Revisit when: counsel confirms the period (proposed in D-071).

### D-197 — Account deletion in chat
Accepted · 2026-10-15 · Privacy · Chat · gap 15, D-178
Decision: the existing deletion job (`social/deletion.py`) also does the following for chat:
- empties the person's messages (no text, no attachment; tombstoned) and sets `sender_id` to null, so others see "Deleted user";
- sets `left_at` on all their memberships;
- ends their DMs.
`app.chat_members` also shows "Deleted user" for a deleted profile.

### D-198 — Gap 25 chat transport trigger as a documented metric
Accepted · 2026-10-15 · Architect · Operations · gap 25
Decision:
- The metric `chat.realtime.estimated_peak_connections` counts distinct active members of conversations with messages in the last 24 hours. This deliberately overestimates concurrency.
- It is compared with `CHAT_REALTIME_CONNECTION_LIMIT` (default 500, the plan's limit).
- The hourly `chat.scale_check` job logs `chat.scale_trigger` at 80%, and alerting pages on it. Admins can see the same numbers at `GET /v1/admin/chat/scale`.
- The counts come from `app.chat_scale_counts()`, which only admins or the worker can call and which never touches content.
Revisit when: the alert fires. Upgrade the Realtime plan first, then evaluate a managed chat provider.

### D-199 — Chat attachments: private media served by the chat API to members only
Accepted · 2026-10-15 · Architect · Chat / Media · D-064, D-134
Decision:
- A message may attach only the sender's own `private` asset in state `clean` or `published`. Public assets and anything not yet scanned are refused (422).
- Members fetch variants through `GET /v1/chat/messages/{id}/attachment/{size}`, authorized by `app.chat_attachment`. There is never a public URL.
- Deleting or removing a message detaches the asset.
