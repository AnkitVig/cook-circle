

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
- A version's snapshot is computed when the version is first published, and `recipe_versions.published_at` freezes it.
- Re-publishing reuses the frozen snapshot. Re-pointing a mapping never recomputes anything (T52). New figures need a new version.
- `value` is the unrounded per-serving value rounded to 0.01 for transport. `display` is rounded from the unrounded value by the shared `nutrition/rounding.py`: energy to 5 kcal, macros to 1 g (0.1 g below 1 g), sodium to 5 mg.
- Portion scaling (`scale_snapshot`) multiplies the transported `value` strings, so the app and the server get the same figure for the same portion (T48).
Revisit when: the dietitian confirms or changes the rounding (E03-C1).

### D-105 — `?servings=` scales amounts; per-serving nutrition stays separate
Accepted · 2026-10-15 · Architect · API
Decision: `GET /v1/recipes/{id_or_slug}?servings=N` scales ingredient amounts by N / yield (quantized to 0.001, half-up, deterministic, FR-07). The response keeps `nutrition` per serving and adds `nutrition_for_servings` = `scale_snapshot(per_serving, N)`. The same call therefore serves "make 8 servings" and "I ate 1.5 servings". Withdrawn catalog recipes return 410 through a SECURITY DEFINER function that reveals only that the recipe was withdrawn.

### D-106 — Publish gate
Accepted · 2026-10-15 · Architect · Content · FR-12
Decision: `POST /v1/admin/recipes/{id}/publish` (editor, aal2) requires:
- the version is `reviewed`;
- its rights row exists, has `display_allowed` and has not expired;
- every ingredient is reviewed;
- the snapshot is `complete`, unless `allow_partial_nutrition = true`. In that case the snapshot is published as partial with `missing` listed, and the audit record notes the choice.
Blockers return 409 `publish_blocked` with `blockers` and `unmapped_ingredients`. Withdrawal sets `withdrawn`, audits, and writes outbox `recipe.withdrawn`. Every staff write is audited, and staff POSTs take an Idempotency-Key.

### D-107 — Mapping review: role separation and a supersede chain
Accepted · 2026-10-15 · Architect · Nutrition
Decision: only `nutrition_reviewer` (or admin) manages mappings and unit conversions; editors cannot. Migration 0004 adds a read policy so reviewers can see draft ingredients. Rules:
- Approving a proposal supersedes the current reviewed mapping.
- Re-pointing inserts a new reviewed row with `supersedes_id`. The old row only changes status to `superseded`; its food is never edited.
- The food's state must match the mapping's state (422 `food_state_mismatch`).
- The partial unique index keeps one reviewed mapping per ingredient and state.

### D-108 — Curated CNF terms, proxies and editorial estimates
Accepted · 2026-10-15 · Architect · Content
Decision:
- Each starter ingredient has a curated list of exact CNF 2015 descriptions. All were checked against the real release. `propose-mappings` inserts one `proposed` mapping per ingredient and never reviews anything.
- Paneer, garam masala, curry leaves and vegetable stock have no CNF generic food and stay unmapped.
- Proxy foods get lower confidence so a reviewer looks twice: ghee to butter oil 0.70, cheese curds to cheddar 0.50, Dijon to yellow mustard 0.50, moong dal to whole mung 0.70, toor dal to pigeon peas 0.80.
- Unit conversions (count weights, spoon densities, edible fractions) and `use_soon_days` are labelled "CookCircle editorial estimate — needs nutrition review".
Revisit when: the dietitian review (E03-C1) or the FDC import.

### D-109 — Public catalog reads take an optional token
Accepted · 2026-10-15 · Architect · Security
Decision:
- Catalog GETs work anonymously (RLS with no user). A bearer token, if sent, is fully verified and its identity is set in RLS, so an aal2 editor can preview a draft through the public detail endpoint.
- The list endpoint returns only `published` recipes.
- Migration 0004 grants USAGE on `extensions` (pg_trgm) to the app and worker roles, and lets the public read the `content_rights` attribution of viewable recipes.
- `Recipe` disables ORM eager defaults: an `INSERT … RETURNING` cannot pass the `can_view_recipe` read policy for a row inserted in the same statement.

### D-140 — Catalog privacy-review fixes and catalog-food logging
Accepted · 2026-10-15 · Architect · Privacy / Domain
Decision: (1) rights rows are readable only for the current version of a published catalog recipe whose rights allow display and haven't expired; (2) the optional-token catalog session applies the same inactive-account check as `get_ctx`; (3) catalog editors act only on catalog recipe versions (user recipes go to trust & safety, D-023); (4) public catalog listings and lookups are catalog-only; (5) `seed` fails closed unless ENVIRONMENT is set explicitly; (6) the worker group lost USAGE on `extensions`. Unpublished draft versions are hidden from non-privileged readers, while the current version and anything ever published stay visible so cook history keeps working (migration 0010). E06-T04: `catalog_food` intake now uses the nutrition engine; unknown nutrients stay null and units without a reviewed conversion return 422 instead of guessing.

## 13. Media pipeline and household subscriptions (E14-T01, E17-T01)

### D-130 — Upload target contract: API PUT now, signed URL later
Accepted · 2026-10-15 · Architect · Media · gap 12
Decision: `POST /v1/media/uploads` creates a `pending`, `private` `media_assets` row (key `quarantine/{user}/{uuid}`, upload window `media_upload_ttl_seconds`, default 15 min) and returns `upload: {method: "PUT", url, headers, auth, expires_at}`. Locally `url` is `PUT /v1/media/uploads/{id}` with `auth: "bearer"`. The owner streams raw bytes; the body is capped at the declared size, and the type is sniffed from magic bytes and must equal the declared type (415 `content_mismatch`). A signed-URL provider returns its URL with `auth: "none"`, and the client contract stays the same. The bytes can be replaced until the worker has processed them (then 409 `upload_closed`). The hourly `media.purge_abandoned` job drops slots still pending an hour after their window.
Revisit when: Supabase/S3 signed uploads are provisioned. The worker's re-sniff then becomes the only type check.

### D-131 — Four buckets with fixed roles
Accepted · 2026-10-15 · Architect · Media · gap 12
Decision: quarantine (original, never served, deleted after processing), private (`{owner}/{asset}/{size}.webp`, streamed only by `GET /v1/media/{id}/variants/{size}` after the RLS row read), public (`{asset}/{size}.webp`, no user id in public paths), and restricted `storage_restricted_bucket` (CSAM evidence under `evidence/{asset}/`, served by no endpoint and skipped by every purge job). Public URLs are Supabase's `/storage/v1/object/public/...` when storage is configured, otherwise the API's `GET /v1/media/public/{id}/{size}`. That route serves only rows that RLS shows to anonymous callers (`published` + `public`), so pending, clean-but-unpublished and blocked assets are never publicly fetchable (T34).

### D-132 — CSAM scanning fails closed; adapters are explicit stubs
Accepted · 2026-10-15 · Architect · Trust & safety · gap 12, D-091
Decision: `CsamScanner` is an interface. With provider `none` (or no key), `NotConfiguredScanner` returns `configured=false`. The asset becomes `clean` but is never `published` or public, and the worker logs `media.not_published`. The PhotoDNA, Safer and Cloudflare adapters raise `NotImplementedError`, because we have no documented API contract to code against. A configured but unimplemented provider makes the job fail and retry until it dead-letters, so the asset stays `pending`. The scan runs on the original bytes before any variant is stored. A match does all of the following: copies the original and a manifest (sha256, provider reference, timestamps) to the restricted bucket; sets `blocked` with empty variants; deletes the quarantine copy; suspends the account (`profiles.status = 'suspended'`, so every authenticated request returns 403); withdraws the account's published media; writes `media.csam_match` and `account.suspend` audit rows; and enqueues `trust_safety.csam_report_required`. That job only records the obligation (an audit row plus an error log). It sends nothing. The filing process lives in `docs/runbooks/csam-response.md`, which is still a draft that counsel must complete before Cycle 3.
Revisit when: a provider agreement is signed. Implement its adapter against the provider's documentation and add a contract test.

### D-133 — Variant sizes without upscaling
Accepted · 2026-10-15 · Architect · Media · T35
Decision: sizes are the longest edge. We produce every size up to the original's longest edge, plus the smallest size that covers the whole image, stored at its original size. For example, a 500 px image gives 320 and 640 (the 640 variant is 500 px). Each variant is rebuilt from raw pixels after EXIF auto-orientation. The ICC profile is converted to sRGB and then dropped, so no EXIF, GPS, XMP or ICC data survives (T35). The output is WebP at quality 80. Decompression bombs are rejected above 40 megapixels: Pillow's warning is treated as an error, and the asset becomes `failed`.

### D-134 — Publication rule
Accepted · 2026-10-15 · Architect · Media · gap 12
Decision: an asset becomes `published` + `public` only when its purpose is `avatar`, `post` or `recipe`, a configured scanner returned no match, and the `ContentClassifier` returned `pass`. With no classifier configured, the interface's no-op returns `pass`. `review` keeps the asset clean and private. `block` sets `blocked`, deletes the variants and is audited, without suspending the account. `receipt` and `chat` media are never public, and the API returns them to their owner only, even though RLS lets aal2 editors and trust_safety staff see the row (a staff path waits for E14-T04). The owner can delete their own media, except blocked media (409 `media_under_review`). Storage objects are removed by the `media.purge_objects` job after the row is gone, never inside the request transaction.

### D-135 — Billing writes go through a definer function and the worker
Accepted · 2026-10-15 · Architect · Security · gap 20, D-094
Decision: migration 0009 adds `subscription_entitlements` (one row per purchaser and store) and `billing_events` (`event_id` primary key). Household members, and support staff, can read the entitlement. Only admin and support staff can read events. The API role has no write policy on either table. The webhook calls `app.record_billing_event(event_id, type, payload)`, a SECURITY DEFINER insert with `ON CONFLICT DO NOTHING` that returns whether the event was new, and enqueues `billing.apply_event` only for new events. Replays return 200 `duplicate`. The worker applies each event once, guarded by `processed_at`. The stored payload is an allow-list of event fields: no price, currency, subscriber attributes or emails. The webhook compares the full `Authorization: Bearer <secret>` header in constant time. It returns 503 `billing_unconfigured` without a secret and 401 on a mismatch. It records events even while `billing.enabled` is off. `GET /v1/billing/entitlement` returns 404 `feature_disabled` while the switch is off.
Consequences: T45 timing is the worker poll interval (1 s idle), well under 5 minutes, and does not depend on client refresh.

### D-136 — RevenueCat event mapping
Accepted · 2026-10-15 · Architect · Commerce · gap 20
Decision:
- INITIAL_PURCHASE and RENEWAL: `active` until `expiration_at_ms`, attached to the purchaser's current household.
- UNCANCELLATION and SUBSCRIPTION_EXTENDED: `active`, and the row stays with its household.
- CANCELLATION: auto-renew is off and access lasts until the period end.
- CANCELLATION with `cancel_reason = CUSTOMER_SUPPORT` (RevenueCat's report of a store refund), or a `REFUND` type: `refunded`, and premium ends at once (T45).
- EXPIRATION: `expired`.
- BILLING_ISSUE: `grace` until `grace_period_expiration_at_ms`, if present.
- PRODUCT_CHANGE: updates `product_id` only.
- TRANSFER: moves the rows to the first known `transferred_to` user and their household.
- Other types are recorded and ignored.

`app_user_id` must be the uuid of one of our existing users. Anything else, including RevenueCat anonymous ids, is recorded with outcome `ignored_unknown_user`. An event older than the row's `last_event_at` (a column added beyond the gap-20 sketch) is ignored, so a late RENEWAL cannot revive a refund. In production, only events marked `environment: PRODUCTION` are applied. Premium means status `active` or `grace` and `current_period_end > now()`.
Revisit when: RevenueCat adds a dedicated refund event type, or we sell non-subscription products.

### D-137 — Purchaser leaving: access follows the period, then the renewal
Accepted · 2026-10-15 · Product · Commerce · gap 20
Decision: leaving a household does not touch the entitlement. The old household stays premium until `current_period_end`, and the response's `purchaser_in_household: false` lets the app show the notice. The purchaser's new household gains access only from the next INITIAL_PURCHASE or RENEWAL, which re-attaches the row to their current household. The old household then has no entitlement from that purchaser.

### D-141 — Admin/public web: BFF sessions, nonce CSP, Cache Components off
Accepted · 2026-10-15 · Architect · Security / Web · amends D-023 (sign-in method for now)
Context: `apps/admin` serves the MFA-gated staff console and the public pages (landing, legal drafts, web account deletion for Google Play, invite landing, deep-link association files) on one Next.js 16 app.
Decision:
- **BFF sessions.** Supabase sessions live only in httpOnly, SameSite=Lax cookies (Secure in production) written by `@supabase/ssr` on the server; client JS never sees an access or refresh token. Every API call is made server-side with `Authorization: Bearer`. Two cookie realms on one origin: `cc-staff` (path `/admin`) and `cc-account` (path `/account`), so a staff session never rides along on public pages.
- **Staff sign-in.** Email one-time code (`shouldCreateUser: false`) then mandatory TOTP to reach `aal2`. Google Workspace OIDC (D-023) is still the target and slots in before the TOTP step. `src/proxy.ts` refreshes sessions and redirects (no session → sign-in, `aal1` → MFA); every page and server action re-verifies the session and aal itself, and the API enforces roles.
- **CSP with per-request nonces** set in `src/proxy.ts` (`script-src 'self' 'nonce-…' 'strict-dynamic'`, `frame-ancestors 'none'`, `object-src 'none'`, `connect-src 'self'` + Supabase URL). Other headers (HSTS in production, nosniff, Referrer-Policy, Permissions-Policy, no-store + noindex on `/admin`, `/account`, `/invite`) come from `next.config.ts`.
- **`cacheComponents` / Partial Prerendering off**, because a PPR static shell can't carry a per-request nonce (Next 16 CSP guide). All pages render per request; the public pages are small, and Cloudflare can still cache the well-known files.
Alternatives: hash-based CSP via experimental SRI (keeps static pages, but experimental); `'unsafe-inline'` scripts (rejected: defeats the CSP).
Revisit when: SRI-based CSP is stable in Next.js, or the public pages need CDN caching.

### D-142a — Security scan baseline (E09-T03, local)
Accepted · 2026-10-15 · Architect · Security
Decision: pip-audit (no known vulnerabilities) and gitleaks (no leaks in history) are clean. `js-yaml` is pinned to ≥4.3.2 through a pnpm override (3 high CPU-exhaustion advisories in the client generator). Five remaining JavaScript advisories (node-forge, braces, sprintf-js, uuid<11, decode-uri-component) are in Expo/Metro build tooling, have no compatible patched release, and only process our own inputs on developer/CI machines; they are listed by GHSA id in the root `package.json` `pnpm.auditConfig.ignoreGhsas`, so any new advisory still fails CI.
Revisit when: each Expo SDK upgrade, or a patched release appears (remove the entry).

---

## 13. Cycle 2: planning, shopping, leftovers, receipts and barcodes (C2-A…C2-D)

Context: the owner asked for the Cycle 2 "pantry automation and planning" backend, built ahead of the gate per D-090: `planning.enabled` defaults on; `barcode.lookup.enabled` and `receipts.import.enabled` default off. Specs: `specs/007-planning-shopping/spec.md`, `specs/008-receipts-barcode/spec.md`. Migration `0008`.

### D-120 — Meal-plan reservations are soft holds on available known stock
Accepted · 2026-10-15 · Architect · Domain · §4 Cycle 2 gate, extends D-016
Decision: each planned meal holds stock in `inventory_reservations` (one row per lot), drawn in cooking's order (D-111) and only from `available = max(0, quantity − active reservations)` of known, same-unit, non-empty lots. A reservation is not a stock movement: lot quantity, version, `inventory_movements` and `pantry_revision` are unchanged (the reserved `plan_reserve` movement kind stays unused). Unknown amounts, other units and to-taste lines are never held (`check_pantry`). If any line is short, the request returns 409 `over_reservation` with every line and writes nothing, unless `accept_partial` is set. Then only what is free is held, and the rest goes to the shopping list. Lock order is membership → plan item → lots by id. Skipping, changing servings or deleting a meal releases its holds (`release_reason`). Only published recipes or the household's own recipes can be planned (422 `recipe_not_shared`), because a private draft would be unreadable to other members. A recipe that later becomes unreadable shows as "Recipe no longer available" and contributes nothing to the shopping list; it never fails the whole week.
Alternatives: reserving through movements (would make a plan look like consumption, violating constitution I); auto-partial without a 409 (hides contention between planned meals); failing on any missing ingredient (planning is how people decide what to buy).

### D-121 — Physical stock wins over plans; a database guard backs the invariant
Accepted · 2026-10-15 · Architect · Domain · constitution IV
Decision: a `BEFORE INSERT OR UPDATE` trigger (`app.check_reservation_within_stock`) rejects any active reservation that would take a lot's active reservations above its known quantity, or that points at a lot of another household, ingredient or unit. The service checks first under the lot's row lock, so the trigger only fires on a bug. Cooking and pantry edits are never blocked by reservations. When stock falls below what is reserved, `GET /v1/pantry/availability` reports `available = 0` and `over_reserved = true`, never a negative number.
Revisit when: users ask to be warned before cooking reserved stock (a confirm-step warning in the cook preview).

### D-122 — Cooking a planned meal goes through the `cook.confirmed` outbox
Accepted · 2026-10-15 · Architect · Domain
Decision: `POST /v1/cook-events` accepts an optional `meal_plan_item_id`. Inside the cook transaction it is only checked (read-only: same household, still planned, same recipe), and it is added to the `cook.confirmed` payload only when set, so existing consumers are unaffected. The planning topic handler only enqueues a `planning.mark_cooked` job (deduplicated by cook), so the outbox relay batch never holds plan-row locks while other handlers make network calls. That job locks the item, marks it `cooked` with the `cook_event_id`, and releases its reservations (`cooked`). It is idempotent. Stock is deducted once, by the cook. The cook path never locks plan rows, so the lock orders never cross. Undoing a cook does not reopen the meal; the household can re-plan it.

### D-123 — Shopping list maths; ticking is a note; "add to pantry" is the only stock write
Accepted · 2026-10-15 · Architect · Domain · D-081, constitution I
Decision: to buy = Σ scaled needs of the week's planned meals − active holds of those meals − free known same-unit stock. If more is needed and the ingredient is present with an unknown amount or in another unit, the line is "check pantry" with no amount (D-016). Staples are listed, never assumed. Regenerating replaces only unticked, plan-generated lines. Ticking never changes stock. `POST /v1/shopping-lists/{id}/add-to-pantry` calls the pantry service and creates a new lot per line, dated today (a purchase is a new lot, FR-03 "two spinach purchases"). The pantry add logic moved from `pantry/routes.py` into `pantry.service.add_items`, the single entry point for adding stock (pantry route, shopping list, receipts). The movement kind is a parameter: `add`, or `import` for receipts.

### D-124 — Leftovers are cooked-portion inventory; exports are plain text and a dependency-free PDF
Accepted · 2026-10-15 · Architect · Domain / Accessibility
Decision: `leftover_batches` belong to one cook. Active batches never exceed the cook's `portions_remaining`, checked under the cook row lock (membership → cook, the same order as intake). Leftovers never touch pantry lots, movements or revision, and never log intake. `use_by_hint` is only what the household typed; the server never invents a date (FR-03). Leftovers share the `planning.enabled` switch. The shopping list exports as UTF-8 plain text (share sheet and copy) and as a small A4 PDF written by `planning/pdf.py`: real, extractable text in Helvetica/WinAnsi, `/Title` and `/Lang` metadata, page breaks. This avoids adding reportlab.
Consequences: characters outside WinAnsi print as `?`, and the PDF is not tagged.
Revisit when: fr-CA or non-Latin item names ship (embed a Unicode font or adopt a PDF library with tagging).

### D-125 — Barcode lookups: isolated ODbL cache, double gate, cached 30 days
Proposed · 2026-10-15 · Architect · Content rights · Part 1d, T51 — **owner and legal review required before enabling**
Decision: `GET /v1/foods/barcode/{gtin}` needs both `barcode.lookup.enabled` and `OPEN_FOOD_FACTS_ENABLED`. Codes are validated by the GTIN mod-10 check digit and stored as GTIN-14. Open Food Facts results live only in `app.external_food_cache`, with provider, licence `ODbL`, attribution and source URL on every row. They are returned with `attribution: "© Open Food Facts contributors"`, and the foods module never touches `food_sources` or `food_nutrients` (T51). Found products are cached for 30 days; not-found for 1 day. Missing nutrients stay null; sodium is converted g → mg; no values are derived. Calls use the configured User-Agent and a 5 s timeout. A per-user limit (120/h) and a global limit (90/min, below Open Food Facts' 100/min) apply. Failures return 503 `lookup_failed`, and the app falls back to manual entry. The cache holds no personal data, so any signed-in request may read or refresh it under RLS.
Revisit when: legal review concludes, or a contracted branded-food provider replaces Open Food Facts (C2-K).

### D-126 — Receipt imports are private to the uploader; only accepted lines become household stock
Accepted · 2026-10-15 · Architect · Privacy · constitution I and II, §11
Decision: `receipt_imports` and `receipt_lines` have RLS own-only (plus household membership on write). Other members cannot see the image, raw text, lines or status; they see only the pantry lots that result. The duplicate guard is a unique `(household_id, image_sha256)` index, so a second upload of the same image by any member is 409 `duplicate_receipt`. This discloses only that this exact image was already imported in the household. §11's `receipt_line_reviews` is folded into the line: proposed ingredient and confidence, the confirmed ingredient, quantity and unit, and status `proposed | accepted | rejected | edited`. Accept requires every line reviewed (task-list C2-B: "the user confirms every line"). It adds only accepted and edited lines through the pantry service, as new lots dated the purchase date, with movement kind `import`. It is idempotent and works once. Its idempotency record stores only a reference (`pantry_revision`, `added_lots`); a replay re-reads the receipt under RLS, so line text never lands in `idempotency_keys`. A receipt can be reviewed or accepted only in the household it was imported into (409 `receipt_other_household` after the user moves); it can still be viewed or deleted.
Open: the privacy review suggested a per-user rather than per-household duplicate guard, because a member learns that this exact image was already imported. The task asked for per-household; the owner should confirm.

### D-127 — Receipt extraction: Claude vision with strict JSON output, line items only
Proposed · 2026-10-15 · Architect · AI · D-053 — **new data use (receipt images to Anthropic): owner and privacy sign-off required before enabling**
Decision: `ReceiptExtractor.extract(image, content_type)`. `AnthropicReceiptExtractor` (the `anthropic` SDK, `AI_RECEIPT_MODEL`, default `claude-sonnet-5-5`, 30 s timeout, one retry, effort low) sends one re-encoded JPEG (decoded with Pillow and pillow-heif, ≤ 2000 px, EXIF/GPS stripped), a fixed system prompt and a fixed instruction, and requests `output_config.format` json_schema output of line items only (text, generic name, quantity, unit, confidence). It does not extract the store, address, card, loyalty or totals; the user sets retailer and date if wanted. Output is re-validated in code. Any non-`end_turn` stop (including `refusal`) or API error falls back to `needs_manual_entry`; server-side model fallbacks are not used, because the deterministic fallback is manual entry. `NullExtractor` is used when no key is configured. Each attempt counts against the `ai.calls` soft limit and emits `ai.call_completed` with provider, model, latency, fallback and reason, tokens and estimated cost. It carries no content and no user or household id. Mapping to ingredients is deterministic trigram similarity over reviewed aliases and names, and is only ever a proposal.
Revisit when: the Cycle 0/2 benchmark (P0-T08) compares this against a dedicated OCR pipeline and other candidates on the intended retailers and languages.

### D-128 — Receipt retention, deletion and export
Accepted · 2026-10-15 · Architect · Privacy · §14 data lifecycle
Decision: images are deleted from the private bucket 30 days after upload by the daily `receipts.retention` job (`image_key` becomes null, `image_deleted_at` is set, and the image endpoint returns 410). The user can delete an import at any time; accepted stock stays, because it is household stock. Account deletion (`privacy/jobs.py`) deletes the user's imports and lines, and queues a `receipts.delete_images` job that removes the stored images after the deletion commits. The data export includes receipts and lines. Line raw text is kept with the import until the user or account is deleted.
Revisit when: counsel sets a retention period for receipt raw text.

### D-129 — No lock is held across a network call in Cycle 2 flows
Accepted · 2026-10-15 · Architect · constitution V
Decision: `common.ratelimit.exceeded_in_own_transaction` counts a rate-limit hit in a short, immediately committed transaction before any outbound call (Open Food Facts, Anthropic). Receipt upload stores the object first, then inserts the row, and deletes the object if the insert hits the duplicate guard. The extraction job reads in one short transaction, calls storage and the model with no transaction open, then writes results in another transaction that locks only the import row. The barcode lookup takes no row locks before its HTTP call, and concurrent first lookups upsert one cache row. The retention job commits each image's row update separately. API and worker engines use `hide_parameters=True`, so SQL parameters (receipt text, diary values) never appear in exception text, `jobs.last_error` or logs.
---

## 13. Mobile app on the real API (Cycle 1, 2026-10-15)

### D-150 — Mobile renders server coverage counts; it never recounts
Accepted · 2026-10-15 · Architect · Mobile / Recommendations
Decision: recommendation cards show "{in_kitchen} of {total} at home" straight from the card's `coverage` (`in_kitchen` = present at home including "check amount"; `have` = known sufficient; `total` = all non-optional lines including staples). Missing and check-amount items are listed by name. Green "all at home" appears only when nothing is missing or unverified and `have ≥ total`. If an older server omits `in_kitchen`, the app falls back to `have`. Row titles and reasons are i18n keys from the server (`rows.*`, `reason.*`); params ending in `_key` are translated first, unknown row keys show a generic title, and reasons with an empty list are dropped rather than rendered half-empty.

### D-151 — Guest → account import is offered once; declining keeps the device copy
Accepted · 2026-10-15 · Product · Mobile · E02-T07, D-093
Decision: on the first account session with guest data (onboarded or a non-empty device pantry), after the age gate and consent screen, the app offers a one-time import of preferences, targets and pantry. Device ingredient ids are matched to server ingredients through `GET /v1/ingredients?q=` by slug, then name, then alias; unmatched items are skipped and listed. Unknown amounts are sent as unknown (null). A successful import marks the profile onboarded and clears the device copy. "Not now" also marks the offer as made but keeps the device data, so nothing is destroyed without an explicit import.
Consequences: the offer flag is per device, not per account; a second account on the same device is not offered the same guest data again.

### D-152 — One UI, two data sources (guest adapters)
Accepted · 2026-10-15 · Architect · Mobile
Decision: screens read through thin adapter hooks (`features/adapters.ts`: profile source, kitchen items, ingredient options) and view models (`CardModel`, `KitchenItem`) filled from the device store in guest mode and from TanStack Query in account mode. Guest mode keeps the device-only domain logic unchanged; the Diary tab and household/settings screens are account-only. Flows that differ in substance (cook confirm, recipe detail) keep two small components that share presentational parts.

### D-153 — Query-key scoping, cache purge and 401 handling
Accepted · 2026-10-15 · Architect · Security · constitution XI
Decision: every personal query key starts with `['account', userId]`; shared kitchen keys add `['household', householdId]`; the public catalog lives under `['catalog']`. Sign-out (user action, `SIGNED_OUT` event, a different user signing in, or any 401 on an authenticated request) cancels and removes all `['account']` queries and clears the mutation cache, then returns to Welcome. The TanStack cache is memory-only (no persister), so no personal API data is written to device storage; the Supabase session stays in chunked SecureStore. Queries never retry 4xx responses.

### D-154 — Idempotency keys are stable per user action
Superseded by D-158 for shared stock, intake and import · 2026-10-15 · Architect · Mobile · constitution V, D-112
Decision: mutations derive their `Idempotency-Key` from the identity of the TanStack variables object (`lib/idempotency.ts`, WeakMap). Retries of the same action reuse the key; each new tap creates a new variables object and a new key. A 409 `insufficient_stock` is never replayed by the server (D-112), so "Use what's left" sends a fresh confirm with `accept_shortfall: true`.

### D-155 — Recommendations refresh lazily and survive rate limits
Accepted · 2026-10-15 · Architect · Mobile · E05
Decision: because each `POST /v1/recommendations` creates a server session, pantry, cook, preference and consent changes only mark recommendations stale; Today refetches when it regains focus or on pull-to-refresh. Filter changes keep the previous results on screen while loading. A 429 keeps the last results with a neutral banner. Skip and Hide remove the card immediately and show an Undo snackbar that calls `/feedback/{id}/undo`; Save toggles optimistically. Swipe right = Save and swipe left = Skip today, with visible labels; the same actions are always available as buttons.

### D-156 — Kitchen freshness: revision polling while focused
Accepted · 2026-10-15 · Architect · Mobile · E04-T05
Decision: while the Kitchen tab is focused, the app polls `GET /v1/household` every 15 s and refetches the pantry only when `pantry_revision` differs from the cached pantry's revision. TanStack's focus manager is wired to `AppState`, so returning to the app refreshes too. A failed refresh with cached data shows a read-only "couldn't refresh" banner. Lot edits send `expected_version`; a 409 `stale_version` puts the returned current lot into the cache, resets the form to it and explains that someone else changed it.

### D-157 — Age gate, consent screen and time zone after first sign-in
Accepted · 2026-10-15 · Product · Mobile · A01, T38, E07-T02
Decision: after sign-in the order is age gate → consent → guest import → onboarding → tabs. The age gate asks for a birth year with nothing pre-selected (decade, then year) and sends a random per-install id kept in SecureStore; `under_age` or `age_gate_locked` shows a respectful block screen whose only action is sign out. The consent screen shows personalization, product analytics and model training, pre-filled from the account's server consents (all off for a new account), with plain-language explanations; "seen" is a hashed device flag (D-159), and the same toggles live in Privacy & data. After a successful attestation, an account still on the default `UTC` zone is set to the device time zone, because the diary day depends on it (§16).
### D-142 — Admin catalog and mapping consoles: role-gated, idempotent, types from the generated client
Accepted · 2026-10-15 · Architect · Web / FR-12
Decision:
- `/admin/catalog` needs `editor` and `/admin/mappings` needs `nutrition_reviewer` (admin implies both, matching `app.is_staff`). Pages and every server action check the role; the API enforces it again.
- Each write form mints one UUID `Idempotency-Key` on the client when it mounts, and the server action forwards it. A double click or retry replays the first result; a new key is minted after a success.
- Response types are imported type-only from `packages/api-client` (generated from OpenAPI); nothing is hand-copied.
- The version editor submits via a transition, not a plain form action, so React's automatic form reset doesn't wipe edits on a validation error.
- The API has no draft listing, so the catalog page lists published recipes and opens drafts by ID. New versions prefill from the current published version; draft-only recipes start blank. Food states default to `raw` because the detail endpoint doesn't return them.
- Re-pointing is labelled in the UI as never changing existing snapshots (T52). Food search only finds foods that already have a reviewed mapping, so reviewers can also paste a food ID.
Revisit when: the API adds `GET /v1/admin/recipes` (drafts), version content reads, and a full food search.

### D-143 — Public recipe pages render per request
Accepted · 2026-10-15 · Architect · Web / gap 5
Context: E11-T01 asks for statically generated `/r/{slug}` pages, but the nonce CSP (D-141) needs per-request rendering.
Decision: `/r/[slug]` renders per request. It reads the API anonymously with a 5-minute fetch cache, so no user data and no token are involved, and Cloudflare can cache the HTML once CSP moves to hashes.
- Nutrition is shown and put in JSON-LD only when the snapshot is `complete`, labelled "estimated". Otherwise the page says nutrition is incomplete.
- Unreviewed recipes show "Draft, not yet reviewed" and are `noindex` and left out of the sitemap.
- Attribution links render only for http(s) URLs.
- "Cook this in CookCircle" uses `cookcircle://recipe/<slug>`; slugs match the app's recipe ids.
- The OG image (`next/og`) shows kcal and protein only when nutrition is complete. Emoji glyphs are fetched by `next/og` from its default Twemoji CDN at render time.
- `SITE_URL` (server-only, runtime) sets canonical, sitemap and Open Graph origins.
Revisit when: CSP can be hash-based (D-141), or the API adds recipe photos.

### D-144 — HTTP 410 for withdrawn recipes comes from the proxy
Accepted · 2026-10-15 · Architect · Web / gap 5
Context: App Router pages can only produce 404 via `notFound()`; there is no 410.
Decision: `src/proxy.ts` checks `GET /r/<slug>` against the API, with a 1-minute in-memory cache per instance. A withdrawn recipe gets a self-contained 410 page (no scripts, nonce'd style). Any other result, or an API failure, falls through to the page, which also renders a "no longer available" message on a race.
Consequences: one extra anonymous API read per uncached `/r/*` view.
Revisit when: Next.js supports custom status codes from pages, or the edge (Cloudflare) can cache the API's 410.

### D-158 — Idempotency keys belong to the user's action, not the request
Accepted · 2026-10-15 · Architect · Mobile · constitution V, D-112 · privacy review B1, S4 · supersedes D-154 for these flows
Context: mutations run with `retry: 0`, so a re-tap after a timeout or 5xx that the server had already committed built a new request with a new key, which could deduct stock or log intake twice.
Decision: cook confirm, cook undo (Cook done screen and You history), log intake (cook done and Diary add), pantry add (Kitchen, onboarding, import) and lot edits keep an `ActionKey` in the screen (`lib/idempotency.ts`, `useActionKey`). The key is derived from a stable signature of the action's inputs. It is reused for every attempt until the server confirms success, and replaced only when the inputs change (amounts, `accept_shortfall`, portions, items) or after success. It is sent explicitly as `Idempotency-Key`. The guest import also records finished steps, so a retry resumes rather than repeating them. Recommendation requests keep one key across a fetch's automatic retries. The per-variables-object key (D-154) remains only for low-risk, naturally idempotent writes (preferences, profile, consents, feedback).
Related: cook and intake mutations refetch on settle, not only on success, so a 409 (`insufficient_stock`, `already_undone`, `cook_undone`, `portion_exceeds_batch`) refreshes the kitchen, history and diary. A 409 `already_undone` counts as success. If an `insufficient_stock` 409 has no `plan`, the app runs a fresh preview and never shows the older one as current.

### D-159 — No raw account ids or emails at rest outside SecureStore; pending invites survive sign-in
Accepted · 2026-10-15 · Architect · Privacy · privacy review S6 + nits · E02-T05
Decision:
- The consent "seen" flag stores a SHA-256 tag of the account id (not the id) in the SQLite flow store and is cleared on sign-out. The old raw-id list is dropped by a persisted-state migration.
- The email address passes from the email screen to the code screen in memory only, never in route params.
- An invite link opened while signed out is kept in SecureStore (24 h expiry) and offered again, with explicit acceptance, once sign-in, age gate, consent and onboarding finish.
- Sign-out also purges catalog food-search and food-amount queries, which can reveal what someone ate.
- Cache writes after a mutation check that the key still exists, so nothing is written back after a purge.
- A provider name from Google or Apple fills `display_name` only when the profile has none.
- Guest data stays on the device under D-093; the guest You tab offers "Clear data on this device".
## 13. Community build (E12–E15, Cycle 3 behind switches, 2026-10-15)

### D-160 — Community surfaces answer 404 `feature_disabled` until their switch is on
Accepted · 2026-10-15 · Architect · Social · D-090
Decision: profiles, the graph, feeds and notifications need `social.enabled`. Posting and commenting also need `social.posting.enabled`. "For you" needs `social.for_you.enabled` and user recipes need `ugc.recipes.enabled`. All default to off. A disabled surface returns 404 `feature_disabled`, so an app that doesn't know about it treats it as missing. Reports and the public copyright form work when either `social.enabled` or `ugc.recipes.enabled` is on. Staff moderation tools are never switched off.
Consequences: the Cycle 3 gate controls exposure. Turning the switches off hides the community but leaves the data in place.

### D-161 — Handles: stored lowercase, citext-unique, skeleton check against reserved and verified names
Accepted · 2026-10-15 · Architect · Social · gap 9, T30
Decision:
- Input is trimmed, has any leading `@` removed and is lowercased. Handles must match `^[a-z0-9_.]{3,24}$` and can't start or end with a dot or contain `..`.
- `public_profiles.handle` is `citext UNIQUE`, and a check constraint keeps it lowercase.
- A handle is refused with one neutral message ("That handle isn't available") if it is reserved, or if its confusable skeleton (0→o, 1/i→l, 3→e, 4→a, 5→s, 7→t, 8→b, 9→g, `_` and `.` dropped, rn→m, vv→w) equals that of a reserved or staff-verified handle. The same message covers a handle that is taken or held.
- A handle can change once per 30 days. The released handle is held for 14 days, also when the profile is deleted or the account is deleted.
- Verification can be set only by trust & safety, enforced by a trigger on the column.
Revisit when: research shows that a display-case handle ("ChefAnna") matters to people.

### D-162 — Visibility lives in RLS through SECURITY DEFINER helpers; blocks hide content both ways but a profile only from those its owner blocked
Accepted · 2026-10-15 · Architect · Security · D-061, D-095
Decision:
- Helpers with a pinned `search_path` decide post and recipe visibility: `is_blocked_between`, `has_blocked`, `follows_user`, `is_private_account`, `is_content_held`, `is_tagged_in`, `cook_event_access`, `is_active_member`, `follow_counts`, `handle_in_use`, `open_moderation_case`, `is_integrity_flagged` and `has_posting_restriction`. They avoid recursive policies.
- A blocker can still see the blocked person's profile row, so they can find them and unblock. Content is hidden in both directions.
- People tagged in a post can see it.
- `app.can_view_recipe` is replaced so that user recipes follow their trust tier (gap 10). Catalog behaviour is unchanged.
Alternatives: filtering only in application code (one missed query leaks); hiding the profile both ways (the blocker could never unblock).

### D-163 — Posting a cook: membership at posting time, internal household id, macros only from a complete recipe estimate
Accepted · 2026-10-15 · Architect · Social · gap 8, D-060, T27, T28
Decision:
- A post needs `cook_event_id`. A definer function, `cook_event_access`, says only whether the caller is an active member of the cook's household (`member`, `other` or `none`) and never reveals the household itself. `other` returns 403 `not_a_member`; after that the membership row is locked `FOR SHARE`.
- `public_activities.household_id` is stored only to check tag eligibility and is never serialized.
- With `show_macros=true` the post copies the four core per-serving display values from the recipe version's snapshot, and only if the snapshot is complete. Otherwise the post has no macros.
- The `macros` key is left out of the response, not sent as null, when there are none.
- Media must be the poster's own `published` assets (422 otherwise), with at most 4.
- Tagged people must be active household members with a public profile.

### D-164 — Counters are recomputed from source rows, never incremented
Accepted · 2026-10-15 · Architect · Social · D-062, gap 15
Decision: reaction and comment events (outbox) trigger a recount of the affected post. An hourly `social.recount_counters` job corrects any drift, and account deletion queues a targeted recount. The comment count includes active comments only.
Consequences: handlers are idempotent and replays converge; the cost is one count query per event.
Revisit when: the gap 16 Phase 2 trigger fires, at which point counters move to Valkey (E15-T04).

### D-165 — Following feed includes your own posts; follow-then-block race closed twice
Accepted · 2026-10-15 · Architect · Social · gap 16, T40, T41
Decision:
- Fan-out on read over self plus followees, with keyset pagination on `(created_at desc, id desc)` and an opaque cursor.
- Block and follow transactions take `pg_advisory_xact_lock(hashtextextended(pair))`.
- Every feed, post and comment read also applies `is_blocked_between`, so a follow row left by a race never shows content.

### D-166 — MinHash near-duplicates computed on the fly against the published corpus
Accepted · 2026-10-15 · Architect · Rights · gap 11
Decision:
- Word 3-shingles of the method text (steps only; ingredient lists are facts), 64 permutations of a 64-bit blake2b base hash under universal hashing mod 2^61−1.
- The corpus is published catalog recipes plus community recipes at Tier 1 and above, excluding only the recipe itself. A remix is compared with its source too, so a followers-only recipe can't go public through a remix without review.
- An estimated similarity of 0.8 or more opens a `duplicate_check` case and sets the recipe `in_review`; it never blocks.
Revisit when: the corpus exceeds about 5,000 recipes. Then persist signatures and add LSH banding.

### D-167 — Watch list: out of the repo, normalised matching, review not removal, interstitial withholds results
Accepted · 2026-10-15 · Trust & safety · Safety · gap 13, T37
Decision:
- The list loads from `COOKCIRCLE_WATCHLIST_FILE`, then `COOKCIRCLE_SECRETS_DIR/watchlist_terms`, then `WATCHLIST_TERMS`.
- Matching runs on whole words or phrases after NFKC, casefolding, accent stripping and folding look-alike characters, and on whole hashtags.
- A hit on posted text opens a high-priority case. Matched terms are stored only as case evidence, never logged or returned. Content stays up until a human decides. Matching posts never enter "For you".
- A matching search returns the NEDIC and 9-8-8 interstitial with results withheld until `ack_interstitial` is true. Search is a POST so terms never reach URL access logs. Results are always filtered.
Revisit when: a classifier signal is added (gap 13 "classifier signals"). The guideline needs dietitian review before launch.

### D-168 — One open case per target, monotonic priority, SLAs by severity, every staff call audited
Accepted · 2026-10-15 · Trust & safety · Moderation · FR-13, §13
Decision:
- `app.open_moderation_case` upserts the single open case for a target. Priority only rises and the SLA only shortens.
- SLAs: urgent (csam, self_harm) 1 h; high (eating_disorder, impersonation, copyright, harassment, hate, watch-list hits, complete rights notices) 24 h; normal 72 h. Appeals 72 h.
- Urgent reports hide the target at once, pending review, through the worker.
- Staff actions are hide, restore, remove, warn, suspend_posting and dismiss. They notify the owner and close the reports.
- Every `/v1/admin/moderation/*` call, including reads of evidence, writes an audit row.
- Reporters can't see or edit cases. Owners see only decisions that were acted on, so they can appeal; they never see open reports.

### D-169 — Copyright notices: public, IP-digest limited, hide in the worker, catalog content never auto-hidden
Accepted · 2026-10-15 · Legal · Rights · gap 11, T33
Decision:
- The form needs no sign-in and no CAPTCHA. Pydantic validates it, and it is rate-limited on the `report` limit keyed by an HMAC of the IP; only the digest is stored.
- A notice is complete when it has a good-faith statement, an accuracy statement and a signature.
- For a complete notice about community content, the worker places a `rights_notice` hold, opens a high-priority case and notifies the author, within seconds (the requirement is 1 h).
- Notices about licensed catalog content open a case but are not hidden automatically, because an anonymous form must not be able to take the catalog down.
- Three notices upheld within 12 months suspend posting with no end date (`repeat_infringer`) until staff lift it.
Revisit when: counsel confirms the DMCA agent and the Canadian notice-and-notice handling.

### D-170 — Deterministic ingredient-line parser with a fixed confidence table
Accepted · 2026-10-15 · Architect · UGC · gap 10, T32
Decision:
- The grammar reads quantity, unit, name and note.
- Only exact unit factors are used (kg, l, oz, lb; never ingredient densities).
- Names resolve through the catalog's `search_ingredients`. Confidence is 0.95 for an exact name or alias, 0.90 after plural folding, 0.80 when the name ends with the ingredient, 0.50–0.70 for partial matches.
- Below 0.8 the author must confirm. A line with no candidate is `unmapped`.
Alternatives: an LLM parser (constitution IV: mappings that affect nutrition stay deterministic; an AI may later only *suggest*).

### D-171 — Per-kind social notification preferences live in their own table
Accepted · 2026-10-15 · Architect · Notifications · gap 18
Context: the identity endpoint `/v1/me/notification-preferences` validates `kind` against a fixed list and replaces every row on PUT, so per-kind social rows in `notification_preferences` would break it or be wiped.
Decision:
- Channel master switches and quiet hours stay in `notification_preferences` under kind `social`, which reuses the existing table and endpoint.
- Per-kind toggles (reaction, comment, reply, follow, follow_request, tag, system) go in `social_notification_prefs`, served by `/v1/notifications/preferences`.
- Resolution order: per-kind, then `social`, then defaults (in-app and push on, email off). System notices are always delivered in-app.

### D-172 — Notification grouping, push cap and quiet hours
Accepted · 2026-10-15 · Architect · Notifications · gap 18, T43
Decision:
- Merge into the newest *unread* row with the same group key created within 15 minutes. Only a new row can push.
- At most 5 social pushes per recipient per local day; system notices are not capped.
- During quiet hours the push is deferred to the window's end rather than dropped.
- Push text is a neutral summary with no nutrition, weight or household data, and is sent only when `notifications.push.enabled` is on.
- Muted and blocked actors never notify.

### D-173 — User recipe versions and nutrition status
Accepted · 2026-10-15 · Architect · UGC · FR-07, D-104
Decision:
- Every edit writes a new `recipe_versions` row, so cooks and posts keep the version they used.
- Confirming an ingredient line updates the current version in place. User versions never get a catalog `published_at`, and cooks copy their own snapshot.
- `nutrition_snapshot` is stored only when every line is mapped with an amount and all four core macros are known. Otherwise it is null and the API says "Nutrition incomplete" with no numbers.
- Labels follow the tier: "Your estimate", "Community estimate, unreviewed", "Reviewed estimate".

### D-174 — "Cooked this week" cold-start definition
Accepted · 2026-10-15 · Product · Social · gap 23
Decision: shown when the first feed page has nothing from anyone else. It contains public posts from public accounts in the last 7 days whose recipe is Tier 3, or Tier 2 with complete nutrition and at least 3 reactions ("high quality"). Blocked, muted, held and integrity-flagged posts are excluded. Posts are ordered by reactions plus twice the comments, then recency, up to 10.
Revisit when: founding-cook data shows a better quality signal (saves, cooks from post).

### D-175 — Trust tier states and Tier 3 by staff only
Accepted · 2026-10-15 · Architect · UGC · gap 10, D-063, T31
Decision:
- Tier 0 is `draft` (household only). Tiers 1–3 are `published`.
- Tier 1 is immediate and needs a public profile.
- Tier 2 runs structural checks synchronously (a step, a mapped ingredient, clean media; 422 on failure) and text and near-duplicate checks in the worker. A pass publishes; a hit sends the recipe to review. A staff `dismiss` promotes it.
- Tier 3 comes only from `POST /v1/admin/moderation/recipes/{id}/feature`, which requires a published Tier 2 recipe, complete nutrition, `rights_confirmed` and no hold. A trigger blocks non-staff writes of Tier 3.
Consequences: the recommender still loads only catalog Tier 3 (`recommendations/data.py`), so featured community recipes are not recommended until that module opts them in (follow-up).

### D-176 — Remix rules
Accepted · 2026-10-15 · Architect · Rights · gap 15, constitution X
Decision:
- Only shared community recipes (Tier 1 and above, published, visible to the remixer) can be remixed. Licensed catalog recipes return 422 `remix_not_allowed`.
- A remix is a new Tier 0 recipe with `remixed_from_id`. Its attribution shows the source title and author handle, or "Original recipe removed" once the source is withdrawn, deleted or no longer visible.

### D-177 — "For you" v1 scoring
Accepted · 2026-10-15 · Architect · Social · D-056
Decision:
- Hand-weighted score: 0.45 recency (1/(1+h/24)) + 0.30 engagement (saturating log of reactions and comments) + 0.15 household cuisine affinity from `taste_profiles` + 0.10 if the author is followed.
- At most two posts per author.
- Candidates are public posts from public accounts in the last 14 days, with the same block, mute and hold filters plus integrity filters (open high or urgent case, posting restriction, watch-list match).
- It stays behind `social.for_you.enabled`.
Revisit when: post impressions are logged, so that cook-from-post and save rates can be learned (D-051 pattern).

### D-178 — Social deletion implementation
Accepted · 2026-10-15 · Architect · Privacy · gap 15, D-096, T39
Decision: `social.deletion.remove_social_footprint` runs first in the account-deletion job and does the following:
- posts move to `deleted` and their caption and macros are cleared;
- media links and tags (by or of the person) are deleted;
- comments become tombstones (text and author cleared);
- reactions, follows, requests, blocks and mutes are deleted;
- user recipes are withdrawn **and detached from the household**, so a household-of-one cascade can't remove other households' cook history;
- their media is made private;
- notifications are deleted, and the person is removed from other people's actor lists;
- the profile is deleted and the handle held for 14 days;
- a counter recount is queued.
Moderation cases, reports, notices and restrictions are kept. `social.purge_deleted` runs daily and hard-deletes posts after 30 days, and also withdrawn user recipes that no cook references.

### D-179 — Community writes need a public profile, attestation where the PRD requires it, rate limits and idempotency
Accepted · 2026-10-15 · Architect · Security · FR-13, D-024
Decision:
- Posting, commenting, reacting, following and Tier 1–2 recipes need a public profile (403 `public_profile_required`), so household users stay undiscoverable.
- `require_attested` applies to posting, commenting and following (and follow requests), as the PRD requires.
- `social.write` limits every social write and `report` limits reports.
- Creating posts, comments, reports, recipes and remixes, and staff case actions, need an Idempotency-Key.
- Reports on `message` return 404 until chat ships.

### D-145a — Staff-featured community recipes are recommendable
Accepted · 2026-10-15 · Architect · Recommendations · gap 10, T31
Decision: the recommender's candidate pool is every published Tier 3 recipe, catalog or community (Tier 3 = staff review + rights confirmed + full macro mapping). Tiers 1–2 never enter recommendations. The catalog cache key also covers Tier 3 community recipes so a newly featured recipe appears without waiting for the cache to expire.

---

## 14. Mobile app, Cycle 2 screens and remaining Cycle 1 gaps (2026-10-15)

### D-180 — Mobile reads `/v1/config` switches and fails closed
Accepted · 2026-10-15 · Architect · Mobile · D-090
Decision: the app reads `GET /v1/config` and shows planning (Plan tab, "Plan this", leftovers, shopping lists) only when `planning.enabled` is on, receipt import only when `receipts.import.enabled` is on, and barcode lookup only when `barcode.lookup.enabled` is on. If config can't be loaded, the app uses the server's defaults: planning on, receipts and barcode off. Cycle 2 features are account-only; guest mode never shows them. Each screen also handles the API's own 404 `*_unavailable`.

### D-181 — Plans are presented as holds, never stock changes
Accepted · 2026-10-15 · Product · Mobile · D-120..D-122
Decision: every plan screen states that planning holds ingredients but never changes the kitchen. A planned meal shows its reservation lines (held / not enough / to buy / check kitchen). A 409 `over_reservation` shows the server's lines and an explicit "Hold what's left" choice (`accept_partial: true`); nothing is reserved partially without that tap. The week runs Monday–Sunday in the local calendar, and the week's plan is created idempotently (PUT) before the first item is added. "I cooked this" from a planned meal sends `meal_plan_item_id`.

### D-182 — Shopping ticks are notes; leftovers are portions, not stock
Accepted · 2026-10-15 · Product · Mobile · D-123, D-124, constitution I
Decision: the shopping list says that ticking doesn't add anything to the kitchen. "Add bought items to kitchen" lists the ticked, not-yet-added items and needs a confirmation. It is idempotent per action (D-158). "Check your kitchen" lines are styled differently (dashed, caution colour) and have no amount. Leftovers can be kept from the cook done screen or from recent cooks, and discarded with a confirmation. "Use by" is shown as the household's own reminder, never as a safety date. Logging a leftover portion is an explicit, private diary action (`cook_portion`).

### D-183 — Binary downloads go to a temporary file, then the share sheet
Accepted · 2026-10-15 · Architect · Privacy · E07-T03, C2-C
Decision: the shopping-list PDF and a completed data export are downloaded with the session token via `expo-file-system` into the app's cache directory, handed to `expo-sharing`, and the local file is deleted afterwards so personal files don't linger on the device. The generated JSON client can't stream to a file, so this is the one place the app builds a request URL itself, from the API contract's paths. The text list uses the generated `exportShoppingListText` and the native share sheet.

### D-184 — Local cook reminders: opt-in, quiet hours, generic text
Accepted · 2026-10-15 · Product · Mobile · E07-T04, D-035
Decision: one daily local notification at a chosen time (4–8 pm), scheduled with `expo-notifications` on this device only. It is off by default, and notification permission is asked only when the person turns it on. If the chosen time falls inside the quiet hours (default 9 pm – 7 am, wrapping midnight), nothing is scheduled and the screen says so. The text is fixed and generic ("What's cooking tonight?"); a guard refuses to schedule text that looks like nutrition. Settings are UI preferences in local storage, available in guest and account modes.

### D-185 — Camera and photo access only at the moment of use
Accepted · 2026-10-15 · Architect · Privacy · constitution XI, App Store 5.1.1
Decision: `NSCameraUsageDescription` and `NSPhotoLibraryUsageDescription` are set in `app.config.ts` (and through the `expo-camera` / `expo-image-picker` plugins) with accurate purposes: the camera is used only for receipt photos and barcodes, and the photo library only to pick a receipt. Microphone permission is disabled (iOS string `false`, Android `RECORD_AUDIO` blocked). Camera permission is requested only when the person taps "Take a photo" or "Start scanning". Choosing a photo uses the system picker, which needs no library permission. If access was denied, the app offers the typed or manual alternative plus a link to Settings.

### D-186 — Barcode results are logged as manual-style diary entries
Accepted · 2026-10-15 · Product · Nutrition · D-125, Part 1d
Decision: a scanned product shows "© Open Food Facts contributors" and its per-100 g/ml values, with "—" for anything not provided. The person confirms an amount, and the app logs a private `manual` entry whose values are the per-100 values scaled to that amount: unknown stays null, a listed 0 stays 0. "Add to kitchen" makes the person pick the matching catalog ingredient and adds a new lot with the amount. Barcode lookups are cached under the user's account scope and purged on sign-out, because they reveal what someone eats.

### D-187 — Receipt review UI: every line decided, privacy stated up front
Accepted · 2026-10-15 · Product · Mobile · D-126..D-128
Decision: the receipt screens state that receipts are private to the uploader, that only accepted lines reach the household kitchen, and that photos are deleted after 30 days. Photos over 10 MB are rejected before upload. The detail screen polls every 3 s while processing. Each line shows the receipt text, the proposed ingredient and its confidence as a percentage, with Accept / Edit / Reject buttons. "Add accepted items" stays disabled until no line is left undecided, and it is idempotent per receipt. The upload sends the image bytes as the request body; this must be verified on a device before the switch is turned on.

### D-188 — fr-CA is a reviewed-later machine draft
Proposed · 2026-10-15 · Product · Localization · D-018, O-001
Decision: `fr-CA.json` now has a full draft translation of `en-CA.json` with `_meta.status: "machine-draft — requires human review (O-001)"`. i18next still falls back to en-CA for any missing key. A human Canadian-French review is required before release.
### D-145 — Admin consoles use the admin read endpoints; page-level notices after removing mutations
Accepted · 2026-10-15 · Architect · Web / FR-12 · amends D-142
Decision:
- `/admin/catalog` lists every catalog recipe, drafts included, from `GET /v1/admin/recipes?status=&q=`.
- The version editor prefills from `GET /v1/admin/recipe-versions/{id}`, using the latest version even when it's a draft. That includes each line's real food state, the rights id and the nutrition assumptions; ingredient names are looked up per distinct ingredient.
- Content rights are picked from `GET /v1/admin/content-rights`. A separate "new rights record" form creates one, with each permission an independent, unticked checkbox (training off by default).
- Re-pointing searches `GET /v1/admin/foods`, which covers every imported food, mapped or not, and shows kcal/100 g, state and reviewed-mapping count. Pasting a food ID still works as a fallback.
- Some actions make their item leave the list: approve, reject, re-point and withdraw. These redirect with `?notice=<code>`, and the page shows a fixed, allow-listed confirmation (`components/Notice.tsx`). An inline message would unmount with its card.
Revisit when: the console gets a shared toast/flash mechanism.
- A message may attach only the sender's own `private` asset in state `clean` or `published`. Public assets and anything not yet scanned are refused (422).
- Members fetch variants through `GET /v1/chat/messages/{id}/attachment/{size}`, authorized by `app.chat_attachment`. There is never a public URL.
- Deleting or removing a message detaches the asset.

---

## 15. Mobile community (Cycle 3: E12–E15, 2026-10-15)

### D-200 — Community UI is switch-gated and adults-only on the client too
Accepted · 2026-10-15 · Architect · Mobile · D-160, D-179, FR-13
Decision: every community surface (tab, profile, feeds, search, posting, comments, inbox, moderation) is hidden unless `social.enabled` is on and the account is adult-attested (`me.profile.adult_attested`). Posting additionally needs `social.posting.enabled`, "For you" needs `social.for_you.enabled` (both also require `social.enabled`), and user recipes need `ugc.recipes.enabled`. If config can't be loaded, everything community stays off. Reading is open once the switches are on. Writes (post, comment, react, follow) are offered only with a public profile, and anyone without one is pointed to the opt-in setup. Guest mode never shows community.

### D-201 — Typed mirror for posts until the API publishes the `PostOut` schema
Accepted · 2026-10-15 · Architect · Mobile · constitution VI
Context: `PostOut` uses a wrap `model_serializer` to omit `macros` when the author didn't opt in. FastAPI therefore publishes it as an untyped object, so the generated client has `{ [key: string]: unknown }` for posts and feeds.
Decision: `features/community-types.ts` mirrors `social/schemas.py` and is applied only at the data boundary (the feed, profile-post and post queries). Generated files are untouched. **Action for the API owner:** declare an explicit JSON schema for `PostOut` (e.g. `json_schema_extra`, or a separate response model) so the client can drop the mirror.

### D-202 — One safety menu on every user-generated surface
Accepted · 2026-10-15 · Product · Trust & safety · FR-13, Apple 1.2
Decision: posts, comments, profiles and user recipes share one overflow menu (`SafetyMenu`): Report (reason sheet with harassment, hate, disordered eating, self-harm, impersonation, spam, nudity, violence, child safety → `csam`, copyright, false health claims, other, plus optional details), Mute and Block (with a plain explanation, and confirmation before blocking), owner actions where relevant, and "Contact us" linking to the published contact page (`EXPO_PUBLIC_SUPPORT_URL`, default `<web>/contact`). Reports are idempotent per action. Urgent reasons show crisis contacts (911 and NEDIC). Undo for blocks and mutes lives in "Blocked and muted".

### D-203 — At most five bottom tabs: Community takes the Plan slot
Accepted · 2026-10-15 · Architect · Mobile · accessibility
Context: Android's bottom navigation supports at most five items (more crashes), and iOS would fold a sixth into "More".
Decision: with community available the tabs are Today, Kitchen, Community, Diary and You. Otherwise Plan keeps its slot. The plan is always reachable as a stack screen (`/plan/week`) from Kitchen ("This week's plan") and You, so planning never depends on which tab is visible.

### D-204 — Photos go through the media pipeline and are never shown before checks
Accepted · 2026-10-15 · Architect · Privacy · D-130, D-091, gap 12
Decision: avatars and post photos are uploaded via `createMediaUpload` → `PUT` of the raw bytes to the returned target (with a bearer token when `auth: "bearer"`) → polling `getMedia` until `published`. If the result is `blocked` or `failed`, the photo is rejected with a neutral message; after 60 s the app says the photo is still being checked and nothing is posted. Without a CSAM provider configured nothing is ever published (D-091), so the UI says so instead of showing the photo. The PUT is the second place the app builds a request itself (the upload target can be a signed provider URL). Camera permission is still asked only at use (D-185).

### D-205 — Posting defaults: followers, macros off, tags need acceptance
Accepted · 2026-10-15 · Product · Social · gap 8, D-163, T27, T29
Decision: a new post defaults to followers-only with macros off. The macros switch explains that a post shows the recipe's per-serving estimate, never what anyone ate. Posts show macros only when the API includes them, and an all-unknown estimate shows nothing rather than zeros. Tags are chosen from household members and appear only after the tagged person accepts, which they can do from the post or the Tags inbox; they can remove themselves later. Feeds merge keyset pages without duplicates (T41). There are no leaderboards, streaks or "top cooks" anywhere (constitution VIII).

### D-206 — User recipes: parse preview, confirm on the recipe page, tiers explained
Accepted · 2026-10-15 · Product · UGC · D-170, D-173, D-175, D-176
Decision: the editor takes free-text ingredient lines and steps (one per line). "Check ingredients" calls the parser and marks each line matched, to confirm, or not matched. Low-confidence or unmapped lines are confirmed on the recipe page with an ingredient search. Nutrition shows only when the server says it's complete; otherwise it reads "incomplete". The visibility picker offers Tier 0 (household), 1 (followers) and 2 (public, after automated checks, with the failed checks listed). Tier 3 is shown only as staff-chosen. Remix makes a private copy credited to the original ("Original recipe removed" once it's deleted). New recipes are private.

### D-207 — Sensitive search and notification text
Accepted · 2026-10-15 · Product · Safety · gap 13, gap 18, D-167, D-172
Decision: community search is a POST with a 400 ms debounce, so terms never appear in URLs. When the API flags the query, the app shows "You're not alone" with tap-to-call and website actions for NEDIC before any results, and loads results only if the person chooses "Continue to results". Inbox rows are rebuilt locally from kind, the first actor's name and the actor count ("Maya and 4 others reacted to your cook") so they are localized; a test asserts the text never contains nutrition. Per-kind in-app/push preferences are editable in the inbox.
