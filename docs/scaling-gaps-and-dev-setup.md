# CookCircle — Scaling Gaps & Dev Setup Guide

Oct 7, 2026 · @Shreya

## Summary

The PRD covers the private MVP well; the 25 missing links sit mostly in the jump from a private household app to a public social network. The five that matter most are: no analytics pipeline (so Cycle 5 has no training data), no defined projection from private cook records to public posts, no UGC rights and trust tiers, no media/CSAM pipeline, and no diet-safety policy for a calorie-tracking social feed. Seven of them are cheap to fix during the MVP. Part 1c resolves all 25 with a decision, schema or spec, and acceptance tests T18–T45, mapped to new epics E10–E18.

Parts 2–6 set up a Mac (with Windows/WSL2 notes), VS Code and Claude Code for this repo: pinned toolchain (Node 24, Python 3.13, Expo SDK 57), committed editor config, `AGENTS.md`/`CLAUDE.md`, permission guardrails and hooks that enforce the PRD's rules, dev-only MCP servers, four subagents and an `implement-fr` skill, then a bootstrap that ends in a green `make verify`.

## Part 1 — Missing links from MVP to full social CookCircle

The PRD is strong on the private household loop (pantry → cook → portion) but thin on the bridge into a public, multi-user social product. Most gaps sit at the hand-off between Cycle 2 and Cycle 3: the private data model has no defined path to a public one. Items are sorted by the cycle in which they start to hurt.

### A. Gaps worth closing during the MVP (cheap now, expensive later)

| # | Area | Missing link | Why it bites later | Fix |
| --- | --- | --- | --- | --- |
| 1 | Product analytics | No event pipeline, schema or tool named. Section 13 wants training data and Section 5 wants pilot metrics, but nothing collects them. | Cycle 5 ranking needs months of clean, consented event history. You cannot backfill exposures you never logged. | Pick PostHog (or similar, EU/CA hosting checked) in Cycle 0. Write an event catalog (`recipe_impression`, `cook_confirmed`, …) with consent purpose per event. |
| 2 | Feature flags & experiments | `experiment_id` exists in the schema, but there is no flag or assignment service. | Kill switches, staged rollouts and A/B tests are scattered `if` statements by Cycle 3. | One flag service (PostHog flags, GrowthBook or Unleash) used by API, worker and app. |
| 3 | Rate limiting store | Section 10 rules out Redis, yet 429 quotas, invite throttles and AI quotas are required. | Postgres counters become hot rows once the feed launches. | Postgres-based limiter for MVP, with an ADR naming Redis/Valkey as the Cycle 3 trigger. |
| 4 | App integrity | No App Attest / Play Integrity check on API calls. | Social spam bots and scripted signups arrive the week public posting opens. | Add device attestation at sign-up in MVP; enforce on write endpoints in Cycle 3. |
| 5 | Public web surface | Recipe share links land on a page, but there is no plan for SEO-indexable recipe pages (schema.org `Recipe`, Open Graph images). | Web search and link previews are the cheapest growth loop for a cooking app. | Render public recipe pages from the admin/Next.js app with structured data and server-made OG images. |
| 6 | Deep links & attribution | Universal Links / App Links are tested for auth only; no deferred deep linking or install attribution. | Invite-a-friend and shared-post installs cannot be measured or routed to the right screen. | Configure `apple-app-site-association` and `assetlinks.json` in Cycle 1; choose a deferred-link approach before Cycle 3. |
| 7 | Quebec / French | A01 says English-first, but Quebec's Bill 96 (French) and Law 25 (privacy impact assessments) apply to Quebec users. | Retrofitting i18n strings and PIA paperwork after launch is slow. | Externalize strings from day one (i18next or Lingui); decide in discovery whether Quebec is in the pilot. |

### B. Gaps that block Cycle 2–3 (private → public)

| # | Area | Missing link | Why it bites | Fix |
| --- | --- | --- | --- | --- |
| 8 | Private → public projection | `cook_events` are household records. There is no rule for what a public "cook activity" exposes, who in the household may post it, or what happens when a member leaves. | The core "Strava for cooks" object is undefined; risk of leaking pantry or macros. | New `public_activities` table: an explicit, per-post opt-in projection (recipe, photo, caption). Macros off by default. Never derived automatically. |
| 9 | Public identity | `public_profiles` is listed but no handle rules, reserved names, impersonation policy or private-account / follow-request option. | Username squatting and impersonation of chefs appear on day one. | Unique case-insensitive handles, reserved list, verified badge process, private-account mode. |
| 10 | User-generated recipes | The catalog is staff-only and rights-gated. No authoring flow, ingredient parsing for free-text recipes, or nutrition for unreviewed recipes. | Staff review cannot keep up with UGC volume; unreviewed nutrition shown as fact is a liability. | Trust tiers: private → friends → public "community, unverified nutrition" → staff-featured. AI-assisted ingredient mapping with visible confidence. |
| 11 | Copyright on UGC | No user content licence in terms, no takedown process, no copy detection. | Users paste blog recipes and photos; takedown requests start immediately. | Terms grant a licence; notice-and-notice (Canada) / DMCA agent (if US); near-duplicate text check against known sources. |
| 12 | Media pipeline | Private storage exists, but no resize/thumbnail/CDN, video transcoding or CSAM hash matching. | Feed images make egress your largest bill; CSAM scanning is a practical obligation for any public photo platform. | Image CDN with on-the-fly transforms, Cloudflare/Azure CSAM scanning or PhotoDNA, video deferred until justified. |
| 13 | Diet-culture safety | The PRD bans guilt streaks and weight leaderboards, but has no policy for pro-eating-disorder content once people can post and comment. | Calorie tracking plus a public feed is a known risk combination; app stores and press will scrutinize it. | Community guideline on extreme dieting, term/hashtag watch list, resource interstitials, macros hidden on public posts by default. |
| 14 | Age and store rating | A01 assumes adults, but there is no age assurance, and UGC changes the App Store / Play rating and obligations. | Teens join social apps regardless; COPPA applies if US users under 13 slip in. | Age gate at sign-up, documented rating, block/report/filter features required by Apple guideline 1.2 before Cycle 3 ships. |
| 15 | Social deletion semantics | Account deletion covers household data, but not comments in other people's threads, reaction counts, reposts or remixes. | Deletion becomes inconsistent and leaves orphaned threads. | Define tombstones ("deleted user"), counter recalculation and remix attribution rules in the deletion ADR. |

### C. Gaps that block Cycle 3–5 at scale

| # | Area | Missing link | Why it bites | Fix |
| --- | --- | --- | --- | --- |
| 16 | Feed architecture | "Chronological following feed" has no fan-out design, counter strategy or cache. | Like counts and timelines on one Postgres primary become write hot spots. | Fan-out-on-read first, materialized timelines for heavy users later; counters in Redis flushed to Postgres. |
| 17 | Search at scale | Postgres FTS + trigram is fine for ingredients, not for people, hashtags, typos and UGC recipes. | Discovery quality drops as content grows. | Set a trigger (e.g. p95 search > 300 ms or 100k recipes) to move to Typesense/Meilisearch/OpenSearch; pgvector for similarity. |
| 18 | Notification fan-out | Reminders are designed; social notifications (likes, comments, follows) are not. | Unbatched pushes annoy users and hit APNs/FCM limits. | Notification table, aggregation ("5 people liked…"), per-type preferences, daily digest email. |
| 19 | Data warehouse & MLOps | Cycle 5 lists dataset tables but no warehouse, feature store, model registry or drift monitoring. | Proprietary ranking cannot be trained, evaluated or rolled back. | Export events to a warehouse (BigQuery/ClickHouse/Snowflake) with consent filters; MLflow-style registry; shadow-mode serving. |
| 20 | Subscriptions | Store billing is noted but no entitlement service; household-level entitlement across iOS/Android is unsolved. | Cross-platform household subscriptions are error-prone to build by hand. | Use RevenueCat (or equivalent) mapped to `household_id`; webhooks into `billing_events`. |
| 21 | Grocery partners | Cycle 4 assumes partners; Canadian grocers have few public APIs. | The commerce cycle may have no viable partner. | Validate partners (e.g. Instacart Developer Platform) during Cycle 2; keep a printable/shareable shopping list as the fallback. |
| 22 | Chat | Managed provider is named generically; encryption, residency and moderation of DMs are open. | Chat is the highest-abuse surface. | Decide friends-only DMs, provider in Canada/US with retention controls, report-in-chat. |
| 23 | Cold start | "Do not launch empty social tabs" but no seeding plan. | An empty feed kills retention. | Seed with staff and invited home cooks; show friends' cooks first; household members auto-suggested as follows. |
| 24 | Team & on-call | 2–4 developers, business-hours support. Social needs moderation coverage and 24/7 incident response. | The team, not the tech, becomes the scaling limit. | Budget outsourced moderation, a community manager and an on-call rotation as Cycle 3 gate items. |
| 25 | Service extraction | The modular monolith has no stated triggers for splitting out media, feed, notifications or search. | Splits happen in a panic instead of on evidence. | Write explicit extraction triggers per module in the architecture ADR. |

## Part 1b — What to add to the PRD before v0.2

Add five ADRs and one new requirement block, and tighten the Cycle 3 gate. None of these change the MVP scope; they stop Cycle 3 from being a rewrite.

### New ADRs (add to Section 22's required list)

| ADR | Decision to record | Decide by |
| --- | --- | --- |
| ADR-11 Analytics & consent events | Tool, event catalog, consent purpose per event, retention, warehouse export path | Cycle 0 |
| ADR-12 Flags & experiments | One flag service for API, worker, app; kill-switch naming | Cycle 0 |
| ADR-13 Private → public projection | `public_activities` model, who may post a household cook, macro visibility, retroactive privacy | End of Cycle 2 |
| ADR-14 UGC trust tiers & rights | Tier rules, review SLAs, licence terms, takedown flow, nutrition labelling for unreviewed recipes | End of Cycle 2 |
| ADR-15 Scale triggers | Numeric triggers for Redis, search engine, read replicas, feed materialization, service extraction | Before Cycle 3 build |

### New requirement block FR-13 (Cycle 3) — Social safety baseline

- [ ] Age gate at sign-up and documented store age rating
- [ ] Report, block and mute on every user-generated surface (profiles, posts, comments)
- [ ] Device attestation enforced on posting, commenting and following
- [ ] CSAM hash matching on every public image before it is visible
- [ ] Diet-safety guideline, watch list and resource interstitial live
- [ ] Macros hidden on public posts unless the author opts in per post
- [ ] Social deletion semantics (tombstones, counters, remixes) covered by tests
- [ ] Named moderation owner, coverage hours and appeal SLA

### Revised Cycle 3 gate

Cycle 3 opens only when: ADR-13, ADR-14 and ADR-15 are accepted; FR-13 passes; the analytics pipeline has at least 8 weeks of consented impression and cook events; and a private sharing pilot (Cycle 2) shows at least one shared cook per active household per month (proposed target, to validate).

&#91;embedded content: release cycles with the added gate items · 5 cycles, 4 gates\]

The gate into Cycle 3 carries the most new work: three ADRs, the safety baseline and staffed moderation all have to exist before public posting opens.

## Part 1c — Gap resolutions

Each of the 25 gaps now has a decision, a spec and acceptance tests. New test IDs continue the PRD's numbering from T18. Vendor names are recommendations to confirm in the matching ADR; every one needs a privacy and residency check before contract.

### Group A — close during the MVP

#### Gap 1 — Analytics pipeline (ADR-11)

**Decision:** PostHog for product analytics, sent server-side for authoritative events and client-side only for UI events. PostHog Cloud has no Canadian region, so either self-host it in the Canadian cloud region or get privacy sign-off for US/EU processing before the pilot.

**Rules:** analytics identity is `HMAC(user_id, analytics_salt)`, never the raw ID or email. No nutrient values, targets, diary entries, ingredient names, receipt text or free text in any event. Every event names its consent purpose; the SDK drops it if that purpose is not granted.

| Event | Source | Properties (allowed) | Consent purpose |
| --- | --- | --- | --- |
| `onboarding_step_completed` | Client | step, ms\_elapsed | product\_analytics |
| `pantry_items_added` | Server | count, method (image/search), has\_quantity\_ratio | product\_analytics |
| `recommendation_session_created` | Server | session\_id, mode, candidate\_count, ranking\_mode, latency\_ms | product\_analytics |
| `recommendation_impression` | Server | impression\_id, recipe\_version\_id, rank, experiment\_id | personalization |
| `recommendation_feedback` | Server | impression\_id, action, reason\_code | personalization |
| `cook_confirmed` | Server (outbox) | cook\_event\_id, recipe\_version\_id, servings\_made, had\_conflict | personalization |
| `intake_logged` | Server | entry\_kind only (no amounts) | product\_analytics |
| `ai_call_completed` | Server | task, provider, model\_version, latency\_ms, fallback\_used, cost\_micros | essential\_ops |

Consent purposes extend `consent_events.purpose`: `essential_ops` (no opt-out, no personal content), `product_analytics`, `personalization`, `model_training` (off by default, Cycle 5 only).

**Acceptance:**

- T18: a user who declines product analytics produces zero `product_analytics` events in a recorded session.
- T19: an automated scan of 1,000 staging events finds no field matching nutrient, ingredient-name or email patterns.
- T20: `cook_confirmed` is emitted exactly once per committed cook event, including after a retried request (driven by the outbox).

#### Gap 2 — Feature flags and kill switches (ADR-12)

**Decision:** split by purpose. Kill switches live in our own Postgres table, so they work when any vendor is down. Rollouts and experiments use PostHog flags.

```sql
CREATE TABLE app.feature_switches (
  key text PRIMARY KEY,               -- e.g. 'ai.explainer.enabled'
  enabled boolean NOT NULL,
  scope text NOT NULL DEFAULT 'global', -- global | platform:ios | platform:android
  reason text NOT NULL,
  updated_by uuid NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);
```

The API caches switches for 30 seconds; the app reads them from `/v1/config` on foreground. Naming: `<area>.<feature>.enabled` (for example `ai.ranker.enabled`, `receipts.import.enabled`, `social.posting.enabled`). Every change writes an `audit_events` row.

**Acceptance:** T21: flipping `ai.explainer.enabled` off makes new recommendation sessions return `ranking_mode: deterministic` within 60 seconds, with PostHog unreachable.

#### Gap 3 — Rate limiting

**Decision:** fixed-window counters in Postgres for the MVP, behind a `RateLimiter` interface so Valkey/Redis can replace it without touching callers.

| Limit key | Window | Max | On breach |
| --- | --- | --- | --- |
| `auth.otp.send:{email_digest}` | 15 min | 5 | 429, retry-after |
| `household.invite:{user_id}` | 24 h | 20 | 429 |
| `recommendations:{user_id}` | 1 min | 10 | 429; app keeps last results |
| `ai.calls:{user_id}` | 24 h | 100 | Deterministic fallback, no error |
| `api.global:{user_id}` | 1 min | 300 | 429 |

**Trigger to move to Valkey:** limiter writes above 200/s sustained, or limiter p95 above 5 ms (ADR-15).

**Acceptance:** T22: 11 recommendation requests in 60 seconds return 10 successes and one 429 with `retryable: true` and a `Retry-After` header.

#### Gap 4 — Device attestation

**Decision:** Apple App Attest and Google Play Integrity, verified server-side. Use Expo's app-integrity module if it covers both platforms at your SDK version, otherwise a small config-plugin wrapper; confirm in the Cycle 0 auth spike.

Flow: app requests a nonce (`POST /v1/attestation/challenge`) → platform attestation → `POST /v1/attestation/verify` → server stores a `device_attestations` row (user\_id, platform, key\_id, verdict, verified\_at, expires\_at).

| Cycle | Enforcement |
| --- | --- |
| MVP | Log-only at sign-up; failures are measured, not blocked |
| Cycle 3 | Required for posting, commenting, following and DMs; failed devices get tighter rate limits, not a CAPTCHA |

**Acceptance:** T23: a request from an emulator without valid attestation can read recipes but receives 403 `attestation_required` on `POST /v1/posts` (Cycle 3).

#### Gap 5 — Public SEO recipe pages

**Decision:** the Next.js admin app also serves public pages at `/r/{slug}`, statically generated and revalidated on publish or withdrawal.

- Only recipe versions with `content_rights.display_allowed = true` and status `published` render.
- JSON-LD `schema.org/Recipe` with name, image, yield, total time, ingredients, steps and nutrition per serving (marked estimated).
- Open Graph image generated per recipe (title, photo, time, kcal/protein per serving).
- `sitemap.xml` lists published recipes; withdrawn recipes return 410 with a short landing message.
- A "Cook this in CookCircle" button uses the deep link in gap 6.

**Acceptance:** T24: withdrawing a recipe makes `/r/{slug}` return 410 within 5 minutes and removes it from the sitemap; Google's Rich Results test passes on three sample pages.

#### Gap 6 — Deep links and invite attribution

**Decision:** one web domain (placeholder `cookcircle.app`) serving `/.well-known/apple-app-site-association` and `/.well-known/assetlinks.json` from the admin app.

| Path | Opens | Cycle |
| --- | --- | --- |
| `/r/{slug}` | Recipe detail | 1 |
| `/invite/{token}` | Household invite acceptance | 1 |
| `/u/{handle}` | Public profile | 3 |
| `/p/{post_id}` | Public post | 3 |

Deferred deep linking without a third-party SDK: invites carry a short human-readable code (e.g. `KITCHEN-4F7Q`) shown on the web landing page; after install, onboarding offers "Have an invite code?". On Android, the Play Install Referrer carries the code automatically. Paid-ads attribution (AdAttributionKit / SKAdNetwork) is out of scope until paid acquisition starts.

**Acceptance:** T25: tapping an invite link with the app installed opens acceptance on both platforms in release builds; without the app, the landing page shows the code and a store link.

#### Gap 7 — Localization and Quebec readiness

**Decision:** i18next + `expo-localization` from the first screen; `en-CA` ships first, `fr-CA` file exists from day one.

- Strings in `apps/mobile/locales/{en-CA,fr-CA}.json` with ICU plurals; units and dates through `Intl`.
- ESLint rule bans hard-coded JSX strings; CI fails on keys missing from either file (an empty `fr-CA` value falls back to English until translated).
- Product decision needed in discovery: is Quebec in the pilot? If yes, `fr-CA` must be complete at launch and a privacy impact assessment under Law 25 is required.

**Acceptance:** T26: switching the device to French (Canada) shows no raw keys and no layout clipping on the Today, Kitchen and Intake tabs.

### Group B — private → public (before Cycle 3)

#### Gap 8 — Private → public projection (ADR-13)

**Decision:** a public post is a new, explicitly authored object that may *reference* a cook event. Nothing is ever published automatically, and nothing is derived from pantry or intake data.

```sql
CREATE TABLE app.public_activities (
  id uuid PRIMARY KEY,
  author_id uuid NOT NULL REFERENCES app.profiles(id),
  cook_event_id uuid REFERENCES app.cook_events(id) ON DELETE SET NULL,
  recipe_version_id uuid REFERENCES app.recipe_versions(id),
  caption text CHECK (char_length(caption) <= 500),
  visibility text NOT NULL CHECK (visibility IN ('followers','public')),
  show_macros boolean NOT NULL DEFAULT false,
  macro_snapshot jsonb,             -- per-serving recipe estimate only, set only if show_macros
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','hidden_by_moderation','deleted')),
  created_at timestamptz NOT NULL DEFAULT now(),
  edited_at timestamptz
);
CREATE TABLE app.public_activity_media (activity_id uuid REFERENCES app.public_activities ON DELETE CASCADE,
  media_asset_id uuid REFERENCES app.media_assets, position smallint, PRIMARY KEY (activity_id, position));
CREATE TABLE app.activity_tags (activity_id uuid REFERENCES app.public_activities ON DELETE CASCADE,
  tagged_user_id uuid REFERENCES app.profiles, status text CHECK (status IN ('pending','accepted','declined')),
  PRIMARY KEY (activity_id, tagged_user_id));
```

**Rules:**

- Only an active member of the household that owns the cook event may reference it, and only at posting time.
- Household members appear only through accepted tags; declining or leaving the household removes the tag.
- Never exposed: pantry contents, household name or size, personal intake amounts, targets. `macro_snapshot` is the recipe's per-serving estimate, not what anyone ate.
- Changing visibility or deleting takes effect in feeds, profiles and public pages within 60 seconds.

**Acceptance:**

- T27: posting a cook with `show_macros=false` returns no nutrient fields from any public endpoint.
- T28: a member removed from the household cannot create a post referencing that household's cook events (403).
- T29: a tagged user who declines disappears from the post for every viewer.

#### Gap 9 — Public identity

```sql
CREATE TABLE app.public_profiles (
  user_id uuid PRIMARY KEY REFERENCES app.profiles(id),
  handle citext UNIQUE NOT NULL CHECK (handle ~ '^[a-z0-9_.]{3,24}$'),
  display_name text NOT NULL CHECK (char_length(display_name) <= 50),
  bio text CHECK (char_length(bio) <= 280),
  avatar_media_id uuid REFERENCES app.media_assets,
  is_private boolean NOT NULL DEFAULT false,
  verified_kind text CHECK (verified_kind IN ('staff','creator','brand')),
  handle_changed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE app.reserved_handles (handle citext PRIMARY KEY, reason text);
CREATE TABLE app.follow_requests (requester_id uuid, target_id uuid, status text, created_at timestamptz,
  PRIMARY KEY (requester_id, target_id));
```

- A public profile exists only when the user creates one; private household users are never discoverable.
- Handle changes at most once per 30 days; the old handle is held for 14 days to stop hijacking.
- Reserved list covers staff and brand names, "cookcircle", "admin", "support" and confusable spellings.
- Verification is staff-granted only; impersonation is a report category with priority review.

**Acceptance:** T30: `Chef_Anna` and `chef_anna` cannot both exist; a reserved handle is rejected with a neutral message.

#### Gap 10 — User-generated recipes and trust tiers (ADR-14)

User recipes reuse `recipes` / `recipe_versions` with `owner_type = 'user'` and a new `trust_tier` column.

| Tier | Visible to | Nutrition label | Eligible for recommendations | How it gets there |
| --- | --- | --- | --- | --- |
| 0 Private | Author's household | "Your estimate" | Author's household only | Default |
| 1 Followers | Followers | "Community estimate, unreviewed" | No | Author choice |
| 2 Public community | Everyone, browse and search | "Community estimate, unreviewed" | No | Author choice + automated checks pass |
| 3 Featured | Everyone | "Reviewed estimate" | Yes | Staff review + rights confirmed + full macro mapping |

**Ingredient parsing:** the author pastes or types ingredient lines; a parser proposes canonical ingredient, amount and unit with a confidence score. Lines below 0.8 confidence need author confirmation. Unmapped lines mark nutrition "incomplete" and macros are hidden, exactly as FR-07 requires for the catalog.

**Automated checks for Tier 2:** media clean (gap 12), text moderation pass, near-duplicate check (gap 11), at least one step and one mapped ingredient.

**Acceptance:** T31: a Tier 2 recipe never appears in `/v1/recommendations`; T32: a recipe with an unmapped ingredient shows "nutrition incomplete" and no macro numbers.

#### Gap 11 — Copyright and takedown

- **Terms of service:** the author grants CookCircle a non-exclusive, worldwide licence to host, display, format and let others save and remix the content inside the service. Model training needs the separate `model_training` consent and is never implied by the licence.
- **Notice handling:** a public form at `/legal/copyright` writes to `rights_notices` (claimant, target object, work claimed, status, received\_at, actioned\_at). Content is hidden pending review when a notice is complete. If you serve US users, register a DMCA designated agent. Confirm Canadian notice-and-notice obligations with counsel.
- **Copy detection:** MinHash over normalised step text and caption against published catalog and community recipes; similarity above 0.8 sends the recipe to review rather than blocking it. Ingredient lists alone are generally treated as facts; written method text and photos are where conflicts arise — confirm the policy with counsel.
- **Repeat infringers:** three upheld notices in 12 months suspend posting.

**Acceptance:** T33: a complete notice hides the target within 1 hour for all viewers except the author and moderators, and the author is notified.

#### Gap 12 — Media pipeline

1. App uploads to a private **quarantine** bucket using a short-lived signed URL (max 15 MB; JPEG, PNG, HEIC, WebP).
2. Worker decodes and re-encodes to WebP at 320/640/1080 px. Re-encoding strips EXIF and GPS.
3. CSAM hash matching (PhotoDNA, Thorn Safer, or Cloudflare's CSAM scanning if images are served through Cloudflare) before anything is visible.
4. Nudity/violence classifier; uncertain results go to the moderation queue.
5. Clean images move to the public bucket behind a CDN; `media_assets.scan_state` goes `pending → clean → published` or `blocked`.

A CSAM match blocks the image, suspends the account, preserves evidence in a restricted store and triggers the mandatory report (Cybertip.ca in Canada; NCMEC if serving the US). Write this runbook with counsel before Cycle 3. Video is out of scope until image cost and moderation load are known.

**Acceptance:** T34: an uploaded image is never fetchable from a public URL while `scan_state` is `pending`; T35: a re-encoded image contains no EXIF or GPS tags.

#### Gap 13 — Diet-culture and eating-disorder safety

- **Product rules:** no public weight data ever; no calorie or macro leaderboards; macros hidden on posts by default; no "lowest calorie" sort in public feeds or search; no streaks tied to eating less.
- **Community guideline:** content promoting extreme restriction, purging, or body-shaming is removed. A dietitian reviews the guideline and moderator guidance before launch.
- **Detection:** a term and hashtag watch list maintained by trust and safety (kept out of the public repo), plus classifier signals; matches go to priority review.
- **Support:** searches matching the watch list show a supportive interstitial with Canadian resources such as the National Eating Disorder Information Centre (NEDIC), and the results are filtered.

**Acceptance:** T36: public post and search endpoints never return another user's intake, targets or weight; T37: a watch-list search shows the interstitial before any results.

#### Gap 14 — Age assurance and store rating

- Neutral age screen at sign-up (year of birth, no default). Under 18 cannot create an account, consistent with assumption A01. Store only `adult_attested_at`, not the birth year.
- Complete Apple's and Google's age-rating questionnaires again when UGC and chat ship; expect a higher rating.
- Apple guideline 1.2 requires filtering of objectionable content, a reporting mechanism, blocking, and published contact information: all are in FR-13.

**Acceptance:** T38: an under-18 entry cannot proceed and cannot retry with a different year in the same install for 24 hours.

#### Gap 15 — Social deletion semantics

| Object | When its author deletes their account |
| --- | --- |
| Public activities, recipes (Tier 0–3) | Removed from all surfaces at once; hard-deleted within 30 days |
| Comments | Text removed; a "Deleted comment" tombstone keeps reply threads intact |
| Reactions, follows | Deleted; a worker recalculates counters within 1 hour |
| Remixes others made of their recipe | Stay; attribution reads "Original recipe removed" |
| Tags of them on others' posts | Removed |
| DMs (Cycle 4) | Sender shown as "Deleted user"; content removed per chat retention policy |
| Moderation and legal evidence | Retained in a restricted store per the documented retention exception |

**Acceptance:** T39: after account deletion, no public endpoint returns the user's handle, avatar, text or images, and counters on others' posts are correct after the recalculation job.

### Group C — scale (Cycles 3–5)

#### Gap 16 — Feed architecture

**Phase 1 (Cycle 3 launch): fan-out on read.** Query followed authors' activities with keyset pagination on `(created_at, id)`, excluding blocked and hidden content.

```sql
CREATE INDEX activities_by_author_time ON app.public_activities (author_id, created_at DESC, id DESC)
  WHERE status = 'active';
CREATE TABLE app.activity_counters (activity_id uuid PRIMARY KEY REFERENCES app.public_activities ON DELETE CASCADE,
  reactions int NOT NULL DEFAULT 0, comments int NOT NULL DEFAULT 0, updated_at timestamptz);
```

Counters update asynchronously from reaction/comment outbox events, never inside the user's request transaction.

**Phase 2 (trigger: feed p95 above 300 ms, or feed queries above 30% of database CPU):** materialized `feed_items(user_id, activity_id, created_at)` filled on write by the worker for authors under 10,000 followers; larger authors are merged in at read time. Counters move to Valkey with a 10-second flush to Postgres.

**Acceptance:** T40: a blocked user's posts never appear in the blocker's feed, including after a follow-then-block race; T41: feed page 2 has no duplicates or gaps when new posts arrive between page loads.

#### Gap 17 — Search at scale

| Stage | Engine | Indexes | Trigger to next |
| --- | --- | --- | --- |
| MVP–early Cycle 3 | Postgres full-text + `pg_trgm` | Ingredients, catalog recipes, handles | p95 search above 300 ms, over 100,000 searchable documents, or typo complaints in research |
| Cycle 3+ | Typesense or Meilisearch, self-hosted in the Canadian region | Public profiles, Tier 1–3 recipes, hashtags | Need for semantic similarity |
| Cycle 5 | Add `pgvector` embeddings | "Recipes like this", ranking features | — |

The search index is fed from the outbox and only ever receives content visible to the searching audience. Private (Tier 0) recipes stay in Postgres, searched within the household.

**Acceptance:** T42: a recipe moved from public to private is unsearchable within 60 seconds.

#### Gap 18 — Notification fan-out

```sql
CREATE TABLE app.notifications (
  id uuid PRIMARY KEY, recipient_id uuid NOT NULL, kind text NOT NULL,   -- reaction | comment | follow | tag | system
  group_key text NOT NULL,          -- e.g. 'reaction:activity:<id>'
  actor_ids uuid[] NOT NULL, object_ref text NOT NULL,
  read_at timestamptz, created_at timestamptz NOT NULL DEFAULT now());
```

- Events with the same `group_key` within 15 minutes merge into one row ("Maya and 4 others liked your cook").
- Preferences are per kind and per channel (in-app, push, email), extending `notification_preferences`.
- Push sends through Expo's push service first, including receipt checks that disable dead tokens; move to direct APNs/FCM only if volume or latency requires it.
- Caps: at most 5 social pushes per user per day; quiet hours respected; optional weekly email digest.

**Acceptance:** T43: 20 reactions to one post within 10 minutes produce one push and one in-app row.

#### Gap 19 — Warehouse and MLOps

1. **Collect:** PostHog events plus nightly export of pseudonymised domain tables (impressions, feedback, cook events) to a warehouse in a Canadian region (BigQuery in Montréal, or self-hosted ClickHouse).
2. **Filter:** every training view joins on current consent; users without `personalization` are excluded from ranking features, and only `model_training` users enter training sets.
3. **Transform:** dbt models define features once, so offline training and online serving use the same definitions.
4. **Track:** MLflow registry for model version, training dataset version, evaluation results; `dataset_lineage` records which users contributed.
5. **Serve:** the first learned ranker (gradient-boosted trees) is a model file loaded in-process by the API; no separate service until gap 25 triggers.
6. **Promote:** shadow mode (log both rankings, show deterministic) → flagged A/B → default, only with credible lift on cook rate and zero restriction violations.
7. **Delete:** deleted or withdrawn users are excluded from the next scheduled retrain (proposed quarterly); the limitation for already-trained weights is documented.

**Acceptance:** T44: a training dataset build fails if any row belongs to a user without current `model_training` consent.

#### Gap 20 — Household subscriptions

**Decision:** RevenueCat for store purchases, with our server as the source of truth for access.

```sql
CREATE TABLE app.subscription_entitlements (
  id uuid PRIMARY KEY, household_id uuid NOT NULL REFERENCES app.households,
  purchaser_user_id uuid NOT NULL, store text NOT NULL, product_id text NOT NULL,
  status text NOT NULL CHECK (status IN ('active','grace','expired','refunded')),
  current_period_end timestamptz NOT NULL, updated_at timestamptz NOT NULL);
```

- Any adult member can buy; the entitlement covers the household.
- If the purchaser leaves, the household keeps access until the period ends, with notice; the purchaser's new household gains it from the next renewal.
- RevenueCat webhooks write `billing_events` (deduplicated by event ID) and then update the entitlement.

**Acceptance:** T45: a refund webhook removes premium features from every member within 5 minutes.

#### Gap 21 — Grocery partners

- **Cycle 2 discovery task:** evaluate the Instacart Developer Platform (check Canadian coverage and terms) and retailer affiliate programmes against: no credential storage, clear disclosure, Canadian availability, data shared.
- **Fallback that always ships:** shopping list via share sheet, copy, and printable PDF.
- **Rule:** affiliate revenue is never a ranking feature; affiliate links are labelled.

#### Gap 22 — Chat

**Decision:** keep chat in our own stack: messages in Postgres, delivery through Supabase Realtime in the same Canadian region, so no new processor handles private messages.

- DMs only between mutual follows or household members; first-message rate limits; requests from others are not allowed in v1.
- No end-to-end encryption in v1, so reported messages can be reviewed; state this plainly in the privacy policy.
- Report-in-chat sends the reported message plus up to 10 surrounding messages to moderation.
- Image attachments use the gap 12 pipeline; retention 12 months (proposed), then deletion.
- Re-evaluate a managed provider if concurrent connections exceed the Realtime plan's limits.

#### Gap 23 — Cold start

1. **Founding cooks:** invite 30–50 home cooks from the pilot to post for 4 weeks before the community opens to everyone.
2. **Pilot-first rollout:** open posting to pilot households before new sign-ups.
3. **Suggestions:** household members and people who joined from your invite link; no contact-book upload in v1.
4. **Empty-feed state:** "Cooked this week" from Tier 3 and high-quality Tier 2 posts, never an empty tab.

#### Gap 24 — Team, moderation and on-call

| Role | Needed from | Coverage |
| --- | --- | --- |
| 2–4 developers, fractional design/QA/dietitian | Cycle 1 | As PRD |
| Trust and safety lead (part-time) | Cycle 2 end | Owns guidelines, watch list, appeals |
| Outsourced moderation vendor | Cycle 3 | 7 days a week; 1-hour SLA for CSAM, self-harm and threats; 24 hours for the rest |
| Community manager | Cycle 3 | Founding cooks, featured recipes |
| Engineering on-call rotation (3+ people or vendor) | Cycle 3 | Paging for SLO breaches and safety incidents |
| Legal counsel on retainer | Cycle 2 end | Terms, takedowns, mandatory reporting |
| Billing and support operations | Cycle 4 | Refunds, store disputes |

#### Gap 25 — Service extraction triggers (ADR-15)

| Module | Extract or upgrade when | To |
| --- | --- | --- |
| Background jobs | Above 500 jobs/s or visible lock contention on `jobs` | Managed queue (Azure Service Bus or SQS) |
| Media processing | Queue backlog above 10 minutes, or API p95 affected by worker CPU | Separate worker pool |
| Feed | Gap 16 phase 2 trigger | Materialized timelines + read replica |
| Notifications | Above 1 million sends/day | Separate service on the managed queue |
| Search | Gap 17 trigger | Dedicated search engine |
| Ranking inference | Model needs a GPU or adds more than 200 ms | Separate inference service |
| Chat transport | Realtime plan connection limits | Managed chat provider |

### Where the resolutions land in the backlog

| New epic | Gaps | Cycle | Tests |
| --- | --- | --- | --- |
| E10 Analytics, flags and limits | 1, 2, 3 | 0–1 | T18–T22 |
| E11 Growth surfaces | 5, 6, 7 | 1 | T24–T26 |
| E12 Social foundation | 8, 9, 14, 15 | 3 | T27–T30, T38, T39 |
| E13 UGC and rights | 10, 11 | 3 | T31–T33 |
| E14 Media and safety | 4, 12, 13 | 1 (log-only) / 3 | T23, T34–T37 |
| E15 Social at scale | 16, 17, 18, 25 | 3–4 | T40–T43 |
| E16 Data and learning | 19 | 3–5 | T44 |
| E17 Monetisation and grocery | 20, 21 | 2–4 | T45 |
| E18 Chat | 22 | 4 | To define with the provider decision |
| Operating model | 23, 24 | 2–3 | Gate checklist items, not automated tests |

## Part 1d — Fetching and displaying nutrition data

The app never calls a nutrition API directly. Reference data is imported in bulk into our own database, reviewed and mapped to canonical ingredients, and recipe nutrition is computed server-side into versioned snapshots. The app displays those snapshots. Live third-party lookups happen only for branded barcodes (Cycle 2), always through our API.

### Sources and their terms

| Source | What it covers | Terms that shape the design | How we fetch it | Role | Cycle |
| --- | --- | --- | --- | --- | --- |
| [Canadian Nutrient File](https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/nutrient-data/canadian-nutrient-file-about-us.html) (Health Canada, 2015) | Generic foods commonly eaten in Canada, including Canadian fortification; English and French names | Free use, but nutrient values may not be modified (rescaling serving size is allowed); cite Health Canada; must not imply endorsement | Bulk CSV download; an [open-data API](https://open.canada.ca/data/en/dataset/90a31d6a-9131-4f31-a156-cd1f3b2717fe) also exists | Primary for Canada-first, especially fortified staples (milk, flour) | 1 |
| [USDA FoodData Central](https://fdc.nal.usda.gov/api-guide) | Foundation Foods, SR Legacy, FNDDS, US branded foods | CC0 public domain; citation requested; API key required, 1,000 requests/hour per IP, and keys found in public code are deactivated | Bulk download for import; API only from the admin mapping tool | Fills foods the CNF lacks; Foundation data for well-analysed items | 1 |
| [Open Food Facts](https://wiki.openfoodfacts.org/ODBL_License) | Crowd-sourced branded products by barcode | ODbL share-alike: a database combined with it must itself be released under ODbL; attribution on every screen using it; custom User-Agent and rate limits | Live API lookup per barcode, server-side | Barcode lookups only, kept in an isolated table, never merged into the core catalog; legal review first | 2 |
| Commercial branded APIs (e.g. Nutritionix, Edamam, FatSecret) | Branded and restaurant foods | Often restrict storage and caching, like Spoonacular in the PRD | Per contract | Only if Cycle 2 research shows branded coverage is a blocker | 2+ |

The CNF is dated (2015 is the current version), so record the release in every `food_sources` row and revisit if Health Canada publishes a new one.

**Precedence rule:** each canonical ingredient maps to exactly one reviewed source food per food state. Prefer the CNF where Canadian formulation differs, otherwise FDC Foundation, then SR Legacy. Never average values across sources.

### Import pipeline (worker job, run on each new source release)

1. **Download** the release files to private storage with a SHA-256 checksum and release label. A monthly job checks for new releases and opens a review task; nothing imports automatically.
2. **Stage** raw rows into a `staging` schema exactly as published.
3. **Normalise** to per-100 g edible portion and to our nutrient codes via a `nutrient_code_map` (CNF NutrientID and FDC nutrient number → `energy_kcal`, `protein_g`, `carb_g`, `fat_g`, `fibre_g`, `sugars_g`, `sat_fat_g`, `sodium_mg`, …). A missing value is `NULL`. The CNF's "assumed zero" source code is stored as `0` with `value_basis = 'assumed_zero'`, which is different from missing.
4. **Seed conversions** from the CNF conversion-factor, refuse and yield files into `unit_conversions` and cooking-yield tables, with provenance.
5. **Diff** against the current release: new, changed and removed foods, with the recipes each change would affect.
6. **Publish** new `food_sources` rows under the new `data_version`. Existing mappings keep pointing at the old version until an editor re-points them; published recipe versions and all cook and intake snapshots never change retroactively.

The importer is idempotent: re-running the same release changes nothing.

### Live lookups (Cycle 2 barcode scanning)

`GET /v1/foods/barcode/{gtin}` → our cache → Open Food Facts (or a contracted provider) → normalise → return with `source` and `attribution`. Results live in `external_food_cache`, separate from `food_sources`, with the provider's licence recorded per row. The user confirms the product and serving before anything is logged. If the lookup fails, the app falls back to manual entry.

### What the server stores and returns

`recipe_versions.nutrition_snapshot` (and the copies on `cook_events` and `intake_entries`):

```json
{
  "basis": "per_serving",
  "servings": 4,
  "status": "complete",
  "nutrients": {
    "energy_kcal": { "value": "512.38", "display": "510" },
    "protein_g":   { "value": "28.41",  "display": "28" },
    "carb_g":      { "value": "63.07",  "display": "63" },
    "fat_g":       { "value": "16.22",  "display": "16" },
    "fibre_g":     null
  },
  "missing": ["fibre_g"],
  "assumptions": ["Chickpeas drained", "Half of the frying oil retained"],
  "sources": [{ "provider": "CNF", "version": "2015" }, { "provider": "FDC", "version": "Foundation 2025-12" }]
}
```

`status` is `complete` (all four core macros mapped), `partial` (some nutrients missing) or `unknown`. Values travel as decimal strings; `display` is rounded by one shared server module so every screen shows the same number. Figures above are fixtures, not real nutrition.

| Endpoint | Returns |
| --- | --- |
| `GET /v1/recipes/{id}?servings=1.5` | Recipe with nutrition scaled to the requested portion |
| `GET /v1/foods/search?q=` | Reviewed catalog foods for quick intake logging (FR-09), with source label |
| `GET /v1/foods/{id}?amount=150&unit=g` | Nutrients for that amount, or 422 if no verified conversion exists |
| `GET /v1/me/intake/summary?date=` | Day totals, count of entries, and `incomplete_entries` so the app can say totals are partial |

### Display rules in the app

- **Recipe card:** kcal and protein per portion with an "est." marker. Unknown shows "—", never 0.
- **Recipe detail:** a simple list of energy, protein, carbohydrate and fat per portion, plus fibre, sugars and sodium when mapped. Changing the portion updates values instantly. An expandable "How we calculated this" shows assumptions and sources.
- **Not a Nutrition Facts table:** do not mimic the regulated Canadian label format, which implies a tested, labelled product.
- **Partial data:** show which nutrients are missing and why ("2 ingredients have no nutrition data"); exclude them from macro matching and day totals.
- **Intake day view:** totals are labelled "based on logged food"; progress toward targets appears only if the user set targets; neutral colours, no red "over" warnings and no praise for eating less.
- **Attribution:** "Nutrition data: Canadian Nutrient File (Health Canada) and USDA FoodData Central" under the expandable section and in Settings → About. Open Food Facts data shows "© Open Food Facts contributors" on every screen that uses it.
- **Accessibility:** values are read as words ("510 calories, 28 grams of protein per portion").
- **Privacy:** nutrient values never appear in notifications, lock-screen text, analytics events or public posts unless the author opts in per post (gap 8).
- **Offline:** cached recipe details include their snapshot and an "as of" time; day totals need a connection.

Rounding proposal for the dietitian to confirm: energy to the nearest 5 kcal, macros to the nearest 1 g (0.1 g below 1 g), sodium to the nearest 5 mg. Calculation always uses unrounded values.

### Tests

- T46: re-importing the same release produces zero row changes.
- T47: a CNF "assumed zero" value is stored as 0 with its flag; a missing value stays `NULL` and displays "—".
- T48: scaling 1 → 1.5 portions in the app matches the server's figure for the same portion.
- T49: a day with one intake entry missing fat shows a partial-total notice and excludes it from the fat total.
- T50: secret scanning finds no FDC API key in the mobile bundle or repo.
- T51: no Open Food Facts value is ever written to `food_sources` or `food_nutrients`.
- T52: an editor re-pointing an ingredient mapping leaves existing cook and intake snapshots unchanged.

&#91;embedded content: nutrition data flow · reference import path and isolated barcode path\]

Reference data reaches the app only through reviewed mappings and versioned snapshots; barcode results stay in their own cache so the ODbL share-alike terms never touch the core catalog.

## Part 2 — Machine setup

Use a Mac if you can: it is the only machine that runs the iOS Simulator and local iOS builds. On Windows, run the backend in WSL2, the Android emulator on Windows, and iOS through EAS cloud builds on a physical iPhone. Pin every version in the repo (`.nvmrc`, `.python-version`, `package.json#packageManager`) rather than relying on what is installed globally.

### Target toolchain

| Tool | Version to pin | Why |
| --- | --- | --- |
| Node.js | 24 LTS (minimum 22.13 for Expo SDK 57 templates) | Expo CLI, admin web, generated API client |
| pnpm | Latest 10.x via Corepack | Monorepo workspaces, strict lockfile |
| Python | 3.13 via uv | FastAPI, SQLAlchemy, Alembic, pytest |
| Expo SDK | 57 (React Native 0.86, React 19.2) | Current stable at time of writing; confirm in Cycle 0 ADR |
| JDK | 17 (Zulu) | Android Gradle builds |
| Xcode | Latest stable from the App Store | iOS Simulator and builds (macOS only) |
| Docker | OrbStack or Docker Desktop | Supabase local stack and real-Postgres tests |

### macOS, step by step

1. Install Xcode from the App Store, open it once, accept the licence, then install a simulator runtime (Settings → Components).
2. Install Homebrew, then the base tools:

```bash
xcode-select --install
brew install git gh fnm watchman cocoapods jq make
brew install --cask orbstack visual-studio-code android-studio zulu@17
brew install supabase/tap/supabase
```

3. Node and pnpm:

```bash
fnm install 24 && fnm default 24
echo 'eval "$(fnm env --use-on-cd)"' >> ~/.zshrc
corepack enable && corepack prepare pnpm@latest --activate
```

4. Python with uv:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
uv python install 3.13
```

5. Android SDK: open Android Studio → SDK Manager → install the latest SDK Platform, Build-Tools, Platform-Tools and an emulator image. Then add to `~/.zshrc`:

```bash
export JAVA_HOME=/Library/Java/JavaVirtualMachines/zulu-17.jdk/Contents/Home
export ANDROID_HOME=$HOME/Library/Android/sdk
export PATH=$PATH:$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools
```

6. Mobile delivery and testing tools:

```bash
npm install -g eas-cli
eas login
curl -fsSL "https://get.maestro.mobile.dev" | bash
brew install k6 terraform azure-cli
```

7. Accounts you need before Cycle 1: Apple Developer Program, Google Play Console, Expo (EAS), Supabase, GitHub, Sentry, and the chosen cloud (Azure or AWS). Put all credentials in a password manager, never in the repo.

### Windows notes

1. Enable WSL2 and install Ubuntu; clone the repo inside the Linux filesystem (`~/code`), not `/mnt/c`.
2. Run steps 3, 4 and 6 inside WSL. Install Docker Desktop with the WSL2 backend.
3. Install Android Studio and JDK 17 on Windows itself; run the emulator there and point Expo at it.
4. iOS: build a development client with `eas build --profile development --platform ios` and install it on a registered iPhone. You cannot run the iOS Simulator on Windows.
5. Install VS Code on Windows with the WSL extension, and open the repo with `code .` from the WSL terminal.

### Verify

```bash
node -v && pnpm -v && uv --version && python3 --version
java -version && adb version && xcrun simctl list devices | head
supabase --version && docker info | head -3 && eas whoami && maestro --version
```

## Part 3 — VS Code setup

Commit the editor config to the repo so every developer and every agent session sees the same formatters, interpreters and read-only rules. The Claude Code extension needs VS Code 1.94 or later.

### Recommended extensions (`.vscode/extensions.json`)

```json
{
  "recommendations": [
    "anthropic.claude-code",
    "ms-python.python",
    "ms-python.vscode-pylance",
    "ms-python.debugpy",
    "charliermarsh.ruff",
    "dbaeumer.vscode-eslint",
    "esbenp.prettier-vscode",
    "expo.vscode-expo-tools",
    "mtxr.sqltools",
    "mtxr.sqltools-driver-pg",
    "supabase.vscode-supabase-extension",
    "redhat.vscode-yaml",
    "ms-azuretools.vscode-containers",
    "hashicorp.terraform",
    "github.vscode-github-actions",
    "eamodio.gitlens",
    "usernamehw.errorlens",
    "streetsidesoftware.code-spell-checker",
    "ms-vscode-remote.remote-wsl"
  ]
}
```

### Workspace settings (`.vscode/settings.json`)

```json
{
  "editor.formatOnSave": true,
  "editor.codeActionsOnSave": {
    "source.fixAll.eslint": "explicit",
    "source.organizeImports.ruff": "explicit"
  },
  "[python]": { "editor.defaultFormatter": "charliermarsh.ruff" },
  "[typescript][typescriptreact][json]": { "editor.defaultFormatter": "esbenp.prettier-vscode" },
  "python.defaultInterpreterPath": "${workspaceFolder}/services/api/.venv/bin/python",
  "python.testing.pytestEnabled": true,
  "python.testing.cwd": "${workspaceFolder}/services/api",
  "typescript.tsdk": "node_modules/typescript/lib",
  "files.readonlyInclude": { "packages/api-client/src/generated/**": true },
  "search.exclude": { "**/node_modules": true, "**/.expo": true, "**/ios": true, "**/android": true },
  "files.associations": { "*.sql": "sql", "AGENTS.md": "markdown" },
  "claudeCode.preferredLocation": "sidebar"
}
```

The `files.readonlyInclude` rule enforces the PRD's "never hand-edit generated types" rule in the editor itself.

### Debug configurations (`.vscode/launch.json`)

```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "API: FastAPI (uvicorn)",
      "type": "debugpy",
      "request": "launch",
      "module": "uvicorn",
      "args": ["cookcircle_api.main:app", "--reload", "--port", "8000"],
      "cwd": "${workspaceFolder}/services/api",
      "envFile": "${workspaceFolder}/services/api/.env"
    },
    {
      "name": "Worker",
      "type": "debugpy",
      "request": "launch",
      "module": "cookcircle_api.worker",
      "cwd": "${workspaceFolder}/services/api",
      "envFile": "${workspaceFolder}/services/api/.env"
    },
    {
      "name": "API: current test file",
      "type": "debugpy",
      "request": "launch",
      "module": "pytest",
      "args": ["${file}", "-x", "-vv"],
      "cwd": "${workspaceFolder}/services/api"
    }
  ]
}
```

For the mobile app, debug JavaScript with React Native DevTools (press `j` in the Expo terminal) rather than a VS Code attach config; it is the supported path on current React Native.

### Tasks

Map VS Code tasks (`.vscode/tasks.json`) to the Makefile targets from Part 5, so `Cmd+Shift+B` runs `make verify`. One source of truth for commands keeps humans, CI and Claude Code running the same checks.

## Part 4 — Claude Code setup

Set Claude Code up so the PRD's rules are enforced by configuration, not by memory: instructions in `AGENTS.md`/`CLAUDE.md`, guardrails in `.claude/settings.json`, specialist subagents, and MCP servers scoped to dev data only. Claude Code needs a paid Claude plan (Pro, Max, Team or Enterprise) or a Console account.

### 1. Install the CLI and the VS Code extension

```bash
# macOS / Linux / WSL
curl -fsSL https://claude.ai/install.sh | bash
# Windows PowerShell (native)
irm https://claude.ai/install.ps1 | iex

claude --version
claude doctor
```

Then install the **Claude Code** extension (`anthropic.claude-code`) in VS Code. The extension bundles its own CLI for the chat panel, but the standalone install is what makes `claude` and `claude mcp add` work in the terminal. Run `claude` once in the repo to sign in.

### 2. Instruction files

```
AGENTS.md                      # canonical rules (copy Section 20 of the PRD)
CLAUDE.md                      # Claude entrypoint, imports AGENTS.md
services/api/CLAUDE.md         # backend-only rules, loaded when working there
apps/mobile/CLAUDE.md          # mobile-only rules
```

`CLAUDE.md` at the root:

```markdown
@AGENTS.md

## Claude-specific workflow
- Start every feature in plan mode. Name the FR and test IDs (e.g. FR-08, T07) in the plan.
- Use the matching docs/plans/<feature>.md. If none exists, write it first and stop for review.
- Run `make verify` before saying a task is done. Report the exact commands run and their results.
- Never edit packages/api-client/src/generated/** or an already-merged Alembic migration.
- Never read .env files or connect MCP tools to production.

## Commands
- make dev | make test-api | make test-mobile | make generate-client | make verify
```

`services/api/CLAUDE.md` (example):

```markdown
- Domain code lives in cookcircle_api/<module>/; modules talk through service interfaces, not HTTP.
- Quantities and nutrients are Decimal. Missing nutrient = None, never 0.
- Shared stock mutations: one transaction, lock lots in ID order, idempotency key, outbox write.
- Tests run against real Postgres (testcontainers or `supabase start`), never SQLite.
```

### 3. Project settings and guardrails (`.claude/settings.json`)

```json
{
  "$schema": "https://json.schemastore.org/claude-code-settings.json",
  "permissions": {
    "allow": [
      "Bash(make lint)", "Bash(make typecheck)", "Bash(make test-api)",
      "Bash(make test-mobile)", "Bash(make generate-client)", "Bash(make verify)",
      "Bash(uv run pytest:*)", "Bash(pnpm --filter:*)", "Bash(git status)", "Bash(git diff:*)"
    ],
    "ask": ["Bash(git push:*)", "Bash(uv run alembic:*)", "Bash(eas build:*)"],
    "deny": [
      "Read(./.env)", "Read(./**/.env)", "Read(./**/.env.*)",
      "Bash(eas submit:*)", "Bash(terraform apply:*)", "Bash(supabase db push:*)",
      "Bash(git push --force:*)"
    ]
  },
  "hooks": {
    "PreToolUse": [
      { "matcher": "Edit|Write", "hooks": [{ "type": "command", "command": "$CLAUDE_PROJECT_DIR/.claude/hooks/protect-paths.sh" }] }
    ],
    "PostToolUse": [
      { "matcher": "Edit|Write", "hooks": [{ "type": "command", "command": "$CLAUDE_PROJECT_DIR/.claude/hooks/format.sh" }] }
    ]
  }
}
```

Check the rule syntax with `/permissions` after saving; Claude Code shows each rule's effective scope there. Personal overrides go in `.claude/settings.local.json` (git-ignored).

`.claude/hooks/protect-paths.sh` — blocks edits to generated code and merged migrations (exit code 2 blocks the tool call and shows the message to Claude):

```bash
#!/usr/bin/env bash
file=$(jq -r '.tool_input.file_path // empty')
case "$file" in
  *packages/api-client/src/generated/*)
    echo "Generated client: run make generate-client instead of editing." >&2; exit 2 ;;
  *services/api/migrations/versions/*)
    if git ls-files --error-unmatch "$file" >/dev/null 2>&1 && git log origin/main --oneline -- "$file" | grep -q .; then
      echo "Merged migration: write a new forward migration." >&2; exit 2
    fi ;;
esac
exit 0
```

`.claude/hooks/format.sh` — formats whatever Claude just wrote:

```bash
#!/usr/bin/env bash
file=$(jq -r '.tool_input.file_path // empty')
case "$file" in
  *.py) uv run --directory services/api ruff format "$file" && uv run --directory services/api ruff check --fix "$file" ;;
  *.ts|*.tsx|*.json) pnpm exec prettier --write "$file" ;;
esac
exit 0
```

Run `chmod +x .claude/hooks/*.sh`.

### 4. MCP servers (`.mcp.json`, project scope)

```json
{
  "mcpServers": {
    "expo":   { "type": "http", "url": "https://mcp.expo.dev/mcp" },
    "supabase": { "type": "http", "url": "https://mcp.supabase.com/mcp?project_ref=<DEV_PROJECT_REF>&read_only=true" },
    "github": { "type": "http", "url": "https://api.githubcopilot.com/mcp/" },
    "sentry": { "type": "http", "url": "https://mcp.sentry.dev/mcp" }
  }
}
```

- **Expo** reads current Expo docs, installs compatible packages, and reads EAS build logs. For simulator screenshots and taps, add `npx expo install expo-mcp --dev` and start Metro with `EXPO_UNSTABLE_MCP_SERVER=1 npx expo start`.
- **Supabase** must point at the dev project only, read-only. The PRD forbids production diary or receipt data in agent context; never add a production project ref.
- Authenticate each server with `/mcp` inside a session.

### 5. Subagents (`.claude/agents/`)

Create four focused agents so the main session delegates instead of doing everything in one context:

| Agent | Job | Tools |
| --- | --- | --- |
| `backend-domain` | FastAPI routes, SQLAlchemy, Alembic, inventory transactions | All |
| `mobile-ui` | Expo Router screens, accessibility labels, TanStack Query keys | All |
| `test-writer` | pytest/Hypothesis property tests, Maestro flows mapped to T01–T17 | All |
| `privacy-reviewer` | Read-only review of auth, RLS, scopes and logging against Section 14 | Read, Grep, Glob |

Example `.claude/agents/privacy-reviewer.md`:

```markdown
---
name: privacy-reviewer
description: Reviews a diff for household/user scope leaks, RLS gaps, secrets and sensitive logging. Use before any PR touching auth, pantry, intake or analytics.
tools: Read, Grep, Glob
---
You review CookCircle changes against docs/requirements.md Section 14 and tests T01, T12, T13.
Check: every query is scoped by user_id or active household membership; no body-supplied user_id;
no diary, receipt or target data in logs or analytics; no service-role key outside the server.
Report findings as: file:line, severity, the rule broken, the fix. Do not edit files.
```

### 6. A reusable task skill (`.claude/skills/implement-fr/SKILL.md`)

```markdown
---
name: implement-fr
description: Implement one CookCircle functional requirement (e.g. FR-08) end to end with its tests.
---
Implement $ARGUMENTS for the current release cycle only.
1. Read docs/requirements.md for $ARGUMENTS, its acceptance criteria and mapped test IDs, and the related ADRs.
2. Write or update docs/plans/$ARGUMENTS.md: API contract, tables touched, transaction boundary, tests. Stop for approval.
3. Implement on a branch named feat/$ARGUMENTS-<slug>.
4. Add tests for every acceptance criterion; real Postgres for anything touching stock or scope.
5. Run make generate-client and make verify. Ask the privacy-reviewer agent to review the diff.
6. Report: behaviour changed, checks actually run with results, remaining limitations.
```

Use it as `/implement-fr FR-08`.

### 7. Working rhythm

1. One task, one branch, one worktree. Run parallel agents in separate `git worktree` directories so two sessions never touch the same migration sequence or generated client.
2. Plan mode first (`/plan`), approve the plan, then let it edit. Use checkpoints to rewind a bad attempt.
3. `make verify` green, privacy review clean, then a human opens and merges the PR.
4. Keep `CLAUDE.md` short. When you correct Claude twice on the same thing, add one line to the relevant `CLAUDE.md`.

## Part 5 — Repo bootstrap (epic E01)

This is the bootstrap PR the PRD asks for: the repo map from Section 20, a working `make verify`, and CI. Do it by hand or hand each step to Claude Code in plan mode; either way, every command below must run green before feature work starts.

### 1. Skeleton

```bash
mkdir cookcircle && cd cookcircle && git init
gh repo create cookcircle --private --source=. --remote=origin
echo "24" > .nvmrc && echo "3.13" > .python-version
mkdir -p apps services packages docs/{architecture,plans} tests/{e2e,evals} infra .claude/{agents,hooks,skills}
cp /path/to/CookCircle_PRD.pdf docs/   # then convert the PRD to docs/requirements.md
```

`pnpm-workspace.yaml`:

```yaml
packages:
  - "apps/*"
  - "packages/*"
```

### 2. Mobile app (Expo)

```bash
npx create-expo-app@latest apps/mobile
cd apps/mobile
npx expo install expo-dev-client expo-router expo-secure-store expo-sqlite expo-image \
  expo-notifications react-native-reanimated react-native-gesture-handler @sentry/react-native
pnpm add @tanstack/react-query zod react-hook-form @hookform/resolvers zustand i18next react-i18next @supabase/supabase-js
eas init && eas build:configure
cd ../..
```

Always add native packages with `npx expo install` so versions match the SDK. Build a development client once per platform (`eas build --profile development`) — Expo Go is not suitable for Apple/Google sign-in and deep-link testing.

### 3. Domain API (FastAPI + uv)

```bash
uv init --package services/api --name cookcircle-api
cd services/api
uv add fastapi "uvicorn[standard]" pydantic-settings "sqlalchemy[asyncio]" asyncpg alembic "pyjwt[crypto]" httpx structlog sentry-sdk opentelemetry-distro
uv add --dev pytest pytest-asyncio hypothesis "testcontainers[postgres]" ruff mypy
uv run alembic init -t async migrations
cd ../..
```

Suggested package layout, one folder per PRD module: `cookcircle_api/{identity,catalog,pantry,nutrition,recommendations,cooking,privacy,admin}/` each with `models.py`, `service.py`, `routes.py`, `schemas.py`.

### 4. Local Supabase (auth, Postgres, storage)

```bash
supabase init
supabase start      # prints the local API URL, anon key and DB URL (port 54322)
```

Ownership rule to write into the RLS/DB-role ADR: Supabase config owns auth and storage; Alembic owns the private `app` schema. Create a dedicated `cookcircle_api` login role that is not the table owner and has no `BYPASSRLS`, exactly as Section 10 requires. Put the local connection strings in `services/api/.env` (git-ignored) and placeholders in `.env.example`.

### 5. Admin web and generated client

```bash
pnpm create next-app apps/admin --ts --app --eslint --src-dir
mkdir -p packages/api-client && cd packages/api-client && pnpm init && pnpm add -D @hey-api/openapi-ts && cd ../..
```

The client is generated from the FastAPI schema, never written by hand (see the Makefile target below).

### 6. Makefile (the single source of commands)

```makefile
.PHONY: setup dev lint typecheck test-api test-mobile generate-client test-e2e eval-recommendations verify

setup:
	corepack enable && pnpm install
	cd services/api && uv sync
	supabase start

dev:
	supabase start
	cd services/api && uv run uvicorn cookcircle_api.main:app --reload --port 8000 & \
	pnpm --filter mobile start

lint:
	cd services/api && uv run ruff check . && uv run ruff format --check .
	pnpm -r lint

typecheck:
	cd services/api && uv run mypy cookcircle_api
	pnpm -r typecheck

test-api:
	cd services/api && uv run pytest -q

test-mobile:
	pnpm --filter mobile test

generate-client:
	cd services/api && uv run python -m cookcircle_api.export_openapi > ../../packages/api-client/openapi.json
	pnpm --filter api-client exec openapi-ts -i openapi.json -o src/generated

test-e2e:
	maestro test tests/e2e

eval-recommendations:
	cd services/api && uv run python -m cookcircle_api.recommendations.eval ../../tests/evals

verify: lint typecheck test-api test-mobile generate-client
	git diff --exit-code packages/api-client   # fails if the contract drifted without regeneration
```

### 7. CI (`.github/workflows/ci.yml`, outline)

1. **api** job: checkout → `astral-sh/setup-uv` → Postgres service container → `make lint typecheck test-api`.
2. **mobile** job: checkout → `pnpm/action-setup` + Node from `.nvmrc` → `pnpm install --frozen-lockfile` → `make test-mobile`.
3. **contract** job: `make generate-client` then `git diff --exit-code`.
4. **security** job: dependency audit (`pnpm audit`, `uv pip audit` or `pip-audit`) and secret scanning (gitleaks).
5. On `main`: build the API container, run the additive migration on staging, deploy staging, run Maestro smoke tests against a staging EAS build. Production stays a manual approval.

### 8. Seed data

Add `make seed` that loads a synthetic household, 20 fixture ingredients with reviewed nutrition, and 10 rights-cleared test recipes. Every test and every agent session uses this data; no real diaries ever leave production.

## Part 6 — Day-one checklist and first agent tasks

Finish the checklist in order; the first five agent tasks then produce the Cycle 0 evidence the PRD requires.

### Checklist

- [ ] Part 2 verify block runs clean on your machine
- [ ] VS Code opens the repo with all recommended extensions and the API interpreter selected
- [ ] `claude doctor` clean; `/mcp` shows Expo, Supabase (dev, read-only), GitHub and Sentry connected
- [ ] `docs/requirements.md` created from the PRD, with FR and T IDs intact
- [ ] `AGENTS.md`, `CLAUDE.md`, `.claude/settings.json`, hooks, agents and the `implement-fr` skill committed
- [ ] `make setup && make verify` green locally and in CI
- [ ] Development builds installed on one iPhone and one Android device
- [ ] ADR-01 to ADR-10 from the PRD and ADR-11/12 from Part 1b drafted

### First agent tasks (run in plan mode, one worktree each)

1. **Bootstrap verification** — "Read AGENTS.md and the Makefile. Run every make target, fix anything that fails, and report each command with its result. Do not add features."
2. **Auth spike (Cycle 0)** — "Implement Apple, Google and email-OTP sign-in in apps/mobile with Supabase Auth, and backend JWT verification in services/api (issuer, audience, expiry, JWKS). Add a test that a body-supplied user\_id is ignored. Report what still needs a release build to verify."
3. **Schema migration 0001** — "Using Section 11, write the first Alembic migration for profiles, households, household\_members and household\_invites in the app schema, with the one-active-household partial index and the non-owner API role. Add RLS policies and a real-Postgres test for T01."
4. **Nutrition spike** — "Import 20 USDA FoodData Central foods into food\_sources/food\_nutrients for a fixture. Implement the per-100 g contribution and per-serving maths with Decimal. Add Hypothesis tests proving a missing nutrient never becomes zero (T06)."
5. **Analytics and flags (gap #1, #2)** — "Draft ADR-11 and ADR-12, add the chosen SDK to mobile and API behind a consent check, and emit `recommendation_impression` and `cook_confirmed` with no diary or pantry payloads."

After these, move to epics E02–E04 with `/implement-fr FR-01`, `FR-02`, `FR-03`.

## Sources

- [Claude Code — Advanced setup (install, requirements, auth)](https://code.claude.com/docs/en/setup)
- [Claude Code — Use Claude Code in VS Code](https://code.claude.com/docs/en/vs-code)
- [Expo — Using MCP with Expo](https://docs.expo.dev/mcp/)
- [Expo — Set up your environment](https://docs.expo.dev/get-started/set-up-your-environment/)
- [Expo SDK 57 changelog](https://expo.dev/changelog/sdk-57)
- [Expo SDK release list](https://expo.dev/sdk)
- CookCircle PRD v0.1 (6 October 2026), attached by the author

* [USDA FoodData Central — API guide (rate limits, licence)](https://fdc.nal.usda.gov/api-guide)
* [Health Canada — Canadian Nutrient File](https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/nutrient-data/canadian-nutrient-file-about-us.html)
* [Health Canada — CNF copyright guidelines](https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/nutrient-data/copyright-guidelines-canadian-nutrient-file.html)
* [Health Canada — CNF FAQ](https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/nutrient-data/frequently-asked-questions-canadian-nutrient-file.html)
* [Open Government Portal — CNF API database](https://open.canada.ca/data/en/dataset/90a31d6a-9131-4f31-a156-cd1f3b2717fe)
* [Open Food Facts — ODbL licence](https://wiki.openfoodfacts.org/ODBL_License)
* [Open Food Facts — API conditions of use](https://support.openfoodfacts.org/help/en-gb/12-api-data-reuse/94-are-there-conditions-to-use-the-api)

Tool commands for Supabase, uv, Maestro, hey-api and GitHub Actions follow their standard documented usage; confirm exact versions in the Cycle 0 ADR before pinning.
