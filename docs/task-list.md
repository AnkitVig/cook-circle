# CookCircle — Delivery task list

The whole product, from today's prototype to the learned ranker, broken into epics and sizeable tasks. Each task is roughly one Spec Kit feature or one reviewable PR series. Decisions referenced as D-xxx / O-xxx are in [decisions.md](decisions.md); FR, T, gap and § references point into [requirements.md](requirements.md).

**Last updated:** 2026-10-15 · **Status:** Cycle 0 in progress (foundation done, device-only prototype done)

## How to use this list

- **One task, one branch, one Spec Kit spec** (`specs/NNN-<slug>`), except `chore` tasks, which go straight to a PR.
- **Sizes** are engineer-weeks (ew) for one developer, including tests. They are planning estimates, not promises (§4).
- **Done** means: acceptance tests named in the row pass in CI, `make verify` is green, privacy review is clean where marked 🔒, the behaviour works on staging, and any decision made along the way is logged in `decisions.md`.
- **Status:** ✅ done · 🟡 in progress · ⬜ not started · ⛔ blocked (reason in the row).
- A task may not start until its **Depends** column is ✅, and a cycle may not start until its **gate** passes.

## Roadmap at a glance

| Phase | Epics | Outcome | Gate to exit | Size |
| --- | --- | --- | --- | --- |
| **0 · Foundation & validation** | P0 | Tooling, prototype, spikes, ADRs, rights-cleared starter content | Cycle 0 gate (§4) | ~10 ew |
| **1 · MVP** | E02–E11, E14a | Private household app in both stores | Cycle 1 gate + MVP checklist (§23) | ~62 ew |
| **2 · Automation & planning** | C2-A…C2-F | Receipts/barcodes, weekly plans, private sharing pilot | Cycle 3 gate (Part 1b) | ~30 ew |
| **3 · Community** | E12–E15 | Profiles, follows, feed, UGC, moderation | Gate into Cycle 4 | ~40 ew + ops staffing |
| **4 · Chat & commerce** | E17, E18, C4-H | Friend chat, subscriptions, grocery handoff | Gate into Cycle 5 | ~22 ew |
| **5 · Own intelligence** | E16 | Learned ranker on consented data | Evidence-gated, no date | ~16 ew |

With 4 developers, Cycle 1 is roughly 14–20 calendar weeks; with 2, roughly 26–36 (§4). Content, nutrition review and store review run in parallel and can dominate the schedule.

## Now / next (the next 6 tasks in order)

1. **P0-T04** Constitution via `/speckit-constitution`
2. **P0-T05** Backfill spec `000-core-kitchen-prototype` from the shipped UI
3. **P0-T06** Auth spike: Apple + Google + email OTP on real devices (D-020)
4. **P0-T07** Nutrition spike: CNF/FDC import of 20 foods and the snapshot maths
5. **P0-T09** Answer open decisions O-003, O-004, O-006
6. **E02** Identity and households, starting with E02-T01

---

## Phase 0 — Foundation and Cycle 0 validation

**Goal:** a working toolchain, the decisions that unblock the MVP, and evidence that auth, nutrition mapping and the core loop are feasible.
**Exit gate (§4 Cycle 0):** approved prototype, feasible nutrition mapping, rights-cleared starter content, a tested native auth flow, and an AI benchmark verdict (deterministic-only is an acceptable verdict).

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| P0-T01 | Machine and repo bootstrap | Toolchain installed; monorepo, Makefile, CI; `make verify` green | E01, D-001…D-008 | — | 1 | ✅ |
| P0-T02 | Spec Kit + Claude Code guardrails | Spec Kit with Claude integration; settings, hooks, 4 subagents, MCP config | D-005 | P0-T01 | 0.5 | ✅ |
| P0-T03 | Device-only core prototype | Onboarding, Today, Kitchen, You, recipe detail, cook review; 21 domain tests | FR-03–FR-08 (device-only), D-011–D-018 | P0-T01 | 2 | ✅ |
| P0-T04 | Project constitution | `.specify/memory/constitution.md` with the 10 principles from Part 7 step 7, reviewed line by line | Guide Part 7 | P0-T02 | 0.2 | ⬜ |
| P0-T05 | Backfill prototype spec | `specs/000-core-kitchen-prototype` (spec, plan, tasks) matching what shipped, with known gaps listed | D-012 | P0-T04 | 0.3 | ⬜ |
| P0-T06 | Auth spike | Apple, Google and email OTP sign-in on a physical iPhone and Android device via dev builds; API verifies JWKS-signed tokens; T12 body-`user_id` test | FR-01, D-020, D-021 | P0-T01 | 1.5 | ⬜ |
| P0-T07 | Nutrition spike | Import 20 FDC/CNF foods into staging tables; per-100 g and per-serving maths in `Decimal`; Hypothesis test that missing never becomes 0 (T06, T47) | FR-07, Part 1d | P0-T01 | 1.5 | ⬜ |
| P0-T08 | AI benchmark | Rights-cleared eval set (`tests/evals`); deterministic vs LLM explainer vs re-ranker on quality, latency, cost, violations; written verdict | §13, D-051, D-053 | P0-T07 | 1.5 | ⬜ |
| P0-T09 | Open decisions closed | O-003 (cloud), O-004 (budget), O-006 (catalog owner) answered in `decisions.md` | — | — | owner | ⬜ |
| P0-T10 | Core ADRs drafted | ADR-01…10 (§22) and ADR-11/12 (gaps 1–2) in `docs/architecture/` | §22, Part 1b | P0-T09 | 1 | ⬜ |
| P0-T11 | Usability test of the prototype | 8–10 sessions split across Indian, American and Canadian home cooks; findings feed E04/E05 specs | §3 | P0-T03 | 1 | ⬜ |
| P0-T12 | Development builds | EAS development clients installed on one iPhone and one Android device; Expo Go dropped for sign-in work | Guide Part 5 | P0-T06 | 0.3 | ⬜ |

---

## Phase 1 — MVP (Cycle 1)

**Gate to exit (§4, §23):** accepted builds in both stores; all critical privacy and inventory tests pass; owned catalog usable; account deletion works; recovery drill succeeds; pilot instrumentation live.

### E02 · Identity, SSO and households — 8 ew 🔒

Goal: real accounts and households replace device-only state, with household and user scopes enforced in the database.

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| E02-T01 | Schema migration 0001 + DB roles | `profiles`, `households`, `household_members`, `household_invites` in `app`; one-active-household partial index; `cookcircle_api` role without BYPASSRLS; RLS policies; real-Postgres T01 | §11, D-022 | P0-T06 | 1.5 | ⬜ |
| E02-T02 | API auth layer | JWKS verification middleware, transaction-local `app.user_id`/`app.household_id`, user-state check, T12 | D-021, D-022 | E02-T01 | 1 | ⬜ |
| E02-T03 | Native sign-in (SSO) | Apple (iOS), Google (both), email OTP screens; SecureStore tokens; sign-out purges caches | FR-01, D-020 | E02-T02 | 1.5 | 🟡 Mobile: Welcome (Apple on iOS, Google only when configured, email 6-digit code with resend cooldown), SecureStore session, sign-out/401 purge (D-153). Pending: not yet run on a device against a live API |
| E02-T04 | Household lifecycle | Household of one on sign-up; invite by email (hashed single-use token, expiry, explicit accept); remove member; transfer ownership; last-owner rule | FR-02, gap 6 | E02-T01 | 1.5 | ⬜ |
| E02-T05 | Invite deep links | `/invite/{token}` universal/app links + human code fallback (`KITCHEN-4F7Q`); Android install referrer | gap 6, T25 | E02-T04 | 0.5 | 🟡 Mobile: `/invite/[token]` route (kept through sign-in, D-159) + join-by-code screen, explicit accept. Pending: Android install referrer; not yet run on a device against a live API |
| E02-T06 | Account deletion | In-app and public web request; scheduled hard delete; household handover rules; T13 | FR-01, §14 | E02-T04 | 1 | ⬜ |
| E02-T07 | Device-data import | First sign-in offers a one-time import of prototype device data (preferences, targets, pantry) with confirmation, then clears the local copy | D-011 | E02-T03, E04-T02 | 0.5 | 🟡 Mobile: one-time import with slug/name/alias matching and skipped list (D-151); unit tested. Pending: not yet run on a device against a live API |
| E02-T08 | Staff SSO for admin | Google Workspace OIDC + mandatory TOTP (`aal2`), `staff_roles`, audited actions | FR-12, D-023 | E02-T02 | 0.5 | 🟡 admin web: email code + staff-role check + TOTP aal2 done (D-141); role-gated catalog/mapping consoles (D-142); Google Workspace OIDC pending |

### E03 · Catalog, nutrition and content — 10 ew (+ content workstream)

Goal: a reviewed, rights-cleared catalog with server-computed nutrition snapshots; the "—" placeholders become real estimates.

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| E03-T01 | Catalog schema | `ingredients`, aliases, food states, `food_sources`, `food_nutrients`, `unit_conversions`, `recipes`/`recipe_versions`, `content_rights` | §11 | E02-T01 | 1.5 | ✅ 0001 tables + migration 0004 (code map, import runs, `staging.cnf_rows`, mapping supersede chain, version `published_at`) |
| E03-T02 | CNF/FDC import pipeline | Worker job: download + checksum, stage, normalise per 100 g, nutrient code map, diff, publish by `data_version`; idempotent (T46); assumed-zero vs missing (T47) | Part 1d | E03-T01, P0-T07 | 2 | 🟡 CNF 2015 via CLI (`download-cnf`, `import-cnf`; staging, code map, assumed-zero, idempotent; T46/T47 pass; real release imports 5,690 foods). Pending: FDC, worker job + monthly release check, release diff |
| E03-T03 | Ingredient mapping tool | Admin UI: map canonical ingredient + food state to one reviewed source food; precedence CNF → FDC Foundation → SR Legacy; re-pointing never changes snapshots (T52) | FR-12, Part 1d | E03-T02, E02-T08 | 1.5 | 🟡 Staff API done (propose/approve/reject/re-point, supersede chain, state check; T52 passes). Admin web `/admin/mappings` (queue, approve/reject/re-point via all-foods search, conversions editor) done and exercised end to end against the local API (D-145). Pending: FDC precedence |
| E03-T04 | Nutrition engine + snapshots | `Decimal` maths, conversions, yield/refuse, `nutrition_snapshot` JSON with status/missing/assumptions/sources; one shared rounding module | §8, Part 1d | E03-T02 | 1.5 | ✅ `nutrition/engine.py` + `rounding.py`; refuse via edible fraction; cooking yield recorded as assumptions only |
| E03-T05 | Recipe publishing workflow | Draft → review → publish/withdraw; publish blocked without rights, mapping coverage and review; withdrawal stops new recommendations | FR-12 | E03-T03 | 1.5 | 🟡 Staff API gate + withdraw (outbox `recipe.withdrawn`, 410 landing) done. Admin web `/admin/catalog` (draft listing, version editor prefilled from the latest version, rights picker + new record, publish check, review/publish/withdraw) done and exercised end to end against the local API (D-145). Pending: recommender consuming the event (E05) |
| E03-T06 | Catalog API + search | `/v1/recipes/{id}?servings=`, `/v1/foods/search`, typeahead over names and aliases (jeera/cumin) with Postgres FTS + trigram | FR-03, FR-07 | E03-T04 | 1 | ✅ Public API; typeahead on the trigram indexes (FTS not needed at this size) |
| E03-T07 | Mobile switches to server catalog | Recipe detail and picker read the API; nutrition rows show real per-serving estimates with "est." and "How we calculated this" | FR-07, Part 1d display rules | E03-T06 | 1 | 🟡 Mobile: recipe detail from `GET /v1/recipes/{slug}?servings=`, picker on `GET /v1/ingredients`, "est." + "How we calculated this". Pending: not yet run on a device against a live API |
| E03-C1 | **Content workstream** (parallel, not engineering) | ~150 reviewed recipes (≥40 each Indian, American, Canadian) with owned photos; cultural review of the 18 drafts; dietitian review of rounding and labels | A09, D-013, D-014, O-006 | O-006 | content | ⬜ |

### E04 · Pantry on the server — 5 ew 🔒

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| E04-T01 | Pantry schema | `pantry_lots` (household-scoped, quantity nullable, unit, dates, location), stock version column | §11, FR-03 | E02-T01, E03-T01 | 0.5 | ✅ |
| E04-T02 | Pantry API | Add (idempotent, no duplicate lots on double tap), edit, remove, unknown amount; staples confirmed explicitly | FR-03 | E04-T01 | 1.5 | ✅ |
| E04-T03 | Mobile pantry on API | Kitchen tab + picker use TanStack Query with household-scoped keys; offline read-only with reconnect message | FR-03, A08, §16 | E04-T02 | 1.5 | 🟡 Mobile: Kitchen + picker on TanStack Query with household-scoped keys; stale-version 409 handling; read-only banner on failed refresh. Pending: not yet run on a device against a live API |
| E04-T04 | Lots and dates | Separate purchase dates (two spinach purchases), opened date, "use soon" heuristic labelled as a heuristic | FR-03 | E04-T02 | 1 | ✅ |
| E04-T05 | Household refresh | Changes by another member appear within 15 s in the foreground (polling/invalidation) | §15 | E04-T03 | 0.5 | 🟡 Mobile: 15 s `pantry_revision` polling while focused + foreground refetch (D-156). Pending: not yet run on a device against a live API |

### E05 · Recommendations and chooser — 6 ew

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| E05-T01 | Server deterministic ranker | Move the device logic to `recommendations/`; PRD §13 weights (pantry 30, use-soon 20, macro fit 25, taste 15, time 10); unavailable parts reweighted; diversity; honest empty state | FR-05, D-017, D-051 | E03-T04, E04-T02 | 2 | ⬜ |
| E05-T02 | Sessions and impressions | `recommendation_sessions`, `impressions` (rank, version, experiment id), cache key by pantry/targets/catalog revision | §13, gap 1 | E05-T01 | 1 | ⬜ |
| E05-T03 | Feedback actions | Cook this / Save / Skip today / Hide with reason; undo; swipe with labelled meaning and identical buttons | FR-06 | E05-T02 | 1 | 🟡 Mobile: Cook this / Save / Skip / Hide-with-reason, Undo snackbar, labelled swipes with button equivalents (D-155). Pending: not yet run on a device against a live API |
| E05-T04 | Meal context | Time available, servings, cuisine/equipment filters at request time; macro fit uses the caller's own targets only | FR-04, FR-05 | E05-T01 | 1 | 🟡 Mobile: mode, cuisine and time-available chips sent at request time. Pending: equipment filter; not yet run on a device against a live API |
| E05-T05 | Explanation facts + optional LLM | Template explanations; `Explainer` interface; LLM paraphrase behind `ai.explainer.enabled` with 3 s deadline and claim validation; T21 | D-053, gap 2 | E05-T01, P0-T08 | 1 | ⬜ |

### E06 · Cooking and intake — 7 ew 🔒

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| E06-T01 | Cook confirmation transaction | Review of actual amounts; one transaction; lots locked in ID order; idempotency key; outbox; insufficient stock returns a reviewable conflict; T07, T08, T10 | FR-08, constitution V | E04-T02 | 2 | ✅ |
| E06-T02 | Concurrency and retry tests | Two concurrent cooks can't deduct the same last 200 g; retries return the same result; undo is a compensating transaction | FR-08 | E06-T01 | 1 | ✅ |
| E06-T03 | Portion logging | Log a share of a cooked batch (0.5 of 4 portions); multiple occasions; the batch is never re-deducted | FR-09 | E06-T01 | 1.5 | ✅ |
| E06-T04 | Other-food logging | Food search from the reviewed catalog; manual calorie/macro entry; never mutates the pantry | FR-09 | E03-T06 | 1 | ✅ |
| E06-T05 | Day view | Totals "based on logged food", partial-data notice (T49), targets shown only if set, neutral colours, local-date semantics across time zones | FR-09, §16 | E06-T03 | 1.5 | 🟡 API done. Mobile Diary tab: day view, partial notice, targets only if set, neutral bars, add (cook portion / food search / manual) and edit/delete. Pending: not yet run on a device against a live API |

### E07 · Settings, privacy, history and sharing — 5 ew 🔒

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| E07-T01 | Settings | Exclusions, targets (versioned), units, time zone, data permissions, sign-out, delete | FR-11 | E02-T03 | 1 | 🟡 Mobile: profile (name, time zone, units), preferences/targets edit via onboarding steps, sign-out, delete. Pending: not yet run on a device against a live API |
| E07-T02 | Consent centre | Per-purpose consent (`essential_ops`, `product_analytics`, `personalization`, `model_training` off) stored in `consent_events` | gap 1, §14 | E07-T01 | 1 | 🟡 Mobile: consent screen after sign-up + toggles in Privacy & data, all off by default. Pending: not yet run on a device against a live API |
| E07-T03 | Data export | User export of private data; household export by owner | §14 | E06-T05 | 0.5 | 🟡 Mobile: request export + status; completed exports download and open the share sheet, local copy deleted after (D-183). Pending: household export by owner |
| E07-T04 | Reminders | Opt-in local notifications; quiet hours; no nutrition on the lock screen | FR-11, D-035 | E07-T01 | 0.5 | 🟡 Mobile: opt-in local daily reminder (expo-notifications), quiet hours, generic text with a no-nutrition guard (D-184). Pending: not yet run on a device against a live API |
| E07-T05 | History and share links | Household cooking history; share a rights-cleared recipe link without user data; withdrawn content has a controlled landing | FR-10 | E03-T05 | 1 | 🟡 Mobile: household cooking history with undo on You. Pending: share links |
| E07-T06 | Accessibility pass | Screen reader labels on every card and action, large text, reduced motion; audit on both platforms | FR-11 | E06-T05 | 1 | 🟡 Labels/roles on every interactive element (scripted audit: 0 missing), 44 pt chips/back button, reduce motion disables swipe and screen transitions. Pending: on-device VoiceOver/TalkBack audit |

### E08 · Infrastructure, operations and admin — 8 ew

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| E08-T01 | Terraform foundation | AWS accounts (dev/staging/prod), VPC per D-031, ECS cluster, ALB, NAT, Secrets Manager, ECR | D-030, D-031, O-003 | P0-T09 | 2 | ⬜ |
| E08-T02 | Edge and DNS | Cloudflare zone, WAF, Authenticated Origin Pulls, Cloudflare Access on `admin.` | D-031 | E08-T01, O-007 | 0.5 | ⬜ |
| E08-T03 | Supabase projects | Staging and prod in the Canadian region; network restrictions to NAT IPs; PITR enabled; SES SMTP for auth email | D-010, D-035, §18 | E08-T01, O-004 | 0.5 | ⬜ |
| E08-T04 | Deploy pipeline | Main → image → additive migration on staging → deploy → Maestro smoke on EAS staging build; production behind approval | D-036 | E08-T01 | 1.5 | ⬜ |
| E08-T05 | Observability | OpenTelemetry → CloudWatch/X-Ray, Sentry in all apps with scrubbing, dashboards and alerts per §18 | D-034 | E08-T04 | 1 | ⬜ |
| E08-T06 | Worker and jobs | `app.jobs` with SKIP LOCKED leases, retries, dead-letter review; outbox relay | D-032 | E02-T01 | 1 | ⬜ |
| E08-T07 | Runbooks and recovery drill | Runbooks (AI outage, auth outage, stock inconsistency, leaked key, stuck deletion, DB restore…); a timed restore drill meeting RPO 1 h / RTO 4 h | §15, §18 | E08-T03 | 1 | ⬜ |
| E08-T08 | Admin operations | Ingestion errors view, kill-switch panel, redacted service health; editor cannot read diaries | FR-12 | E02-T08, E10-T03 | 0.5 | 🟡 kill-switch panel, health, staff roles (with holder list) done; editors use the catalog API only, which never exposes diaries; ingestion errors view pending |

### E10 · Analytics, flags and limits — 3 ew 🔒

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| E10-T01 | Event pipeline | PostHog server + client SDKs, HMAC identity, consent-filtered event catalog; T18, T19, T20 | gap 1, D-040, O-005 | E07-T02 | 1.5 | ⬜ |
| E10-T02 | Rate limiter | `RateLimiter` interface, Postgres fixed windows, limits per gap 3; T22 | D-033 | E02-T02 | 0.5 | ⬜ |
| E10-T03 | Kill switches + flags | `feature_switches`, `/v1/config`, audited changes, PostHog flags for rollouts; T21 | D-041 | E02-T02 | 1 | ⬜ |

### E11 · Growth surfaces — 3 ew

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| E11-T01 | Public recipe pages | `/r/{slug}` statically generated, JSON-LD `Recipe`, OG images, sitemap, 410 on withdrawal; T24 | gap 5 | E03-T05, E08-T02 | 1.5 | 🟡 `/r/[slug]` (server-rendered per request, D-143), JSON-LD, OG image, sitemap, robots, 410 via proxy (D-144) done. Pending: T24 automated test; recipe photos (no photo field in the API yet) |
| E11-T02 | Deep link association | `apple-app-site-association`, `assetlinks.json`; release-build test | gap 6 | E08-T02 | 0.5 | ⬜ |
| E11-T03 | Localization checks | ESLint rule against hard-coded JSX strings; CI fails on missing keys; fr-CA layout test (T26) | gap 7, D-018, O-001 | — | 1 | ⬜ |

### E14a · Device attestation (log-only) — 1 ew

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| E14a-T01 | Attestation at sign-up | Challenge/verify endpoints, `device_attestations`, verdicts measured not enforced | gap 4, D-024 | E02-T03 | 1 | ⬜ |

### E09 · Hardening, beta and store release — 6 ew

| ID | Task | Deliverable and acceptance | Refs | Depends | Size | Status |
| --- | --- | --- | --- | --- | --- | --- |
| E09-T01 | Critical test matrix | Every row of §17 mapped to an automated test or named manual evidence | §17 | E02–E08 | 1.5 | ⬜ |
| E09-T02 | Load and SLO test | k6: 100 active clients, 30 req/s for 15 min, household write hot spots; SLOs per §15 | §15 | E08-T05 | 1 | ⬜ |
| E09-T03 | Security and privacy review | Threat model, dependency and secret scans, privacy-reviewer pass, external pen-test if budget allows | §14 | E09-T01 | 1 | ⬜ |
| E09-T04 | Private beta | TestFlight + Play internal testing with 100–300 pilot households; crash-free ≥ 99.5% | A07, §15 | E09-T01 | 1.5 | ⬜ |
| E09-T05 | Store submission | Listings, privacy labels, age rating, review notes, demo account; both stores accept | §23 | E09-T04 | 1 | ⬜ |

**Cycle 1 total:** E02 8 + E03 10 + E04 5 + E05 6 + E06 7 + E07 5 + E08 8 + E10 3 + E11 3 + E14a 1 + E09 6 = **62 ew** (PRD range 50–70).

---

## Phase 2 — Pantry automation and planning (Cycle 2)

**Gate to exit (Part 1b, revised Cycle 3 gate):** ADR-13, 14, 15 accepted; FR-13 passes; at least 8 weeks of consented impression and cook events; the private sharing pilot shows at least one shared cook per active household per month.

| ID | Task | Deliverable and acceptance | Refs | Size | Status |
| --- | --- | --- | --- | --- | --- |
| C2-A | Barcode lookup | `/v1/foods/barcode/{gtin}` → cache → Open Food Facts in an isolated `external_food_cache` (ODbL, legal review first); user confirms; T51 | Part 1d, §4 | 3 | 🟡 API, cache and T51 done (spec 008, D-125); off until the ODbL legal review. Mobile: scanner (expo-camera, permission at use) + typed-number fallback, ODbL attribution, log to diary as a manual entry from per-100 values or add to kitchen; hidden unless `barcode.lookup.enabled` (D-180, D-186). Pending: not yet run on a device against a live API. |
| C2-B | Receipt import | `ReceiptExtractor` behind a flag; candidates with confidence; the user confirms every line; purchase ≠ stock until confirmed | §13, A05, D-053 | 6 | 🟡 API and worker done (spec 008, D-126…D-129); off until the accuracy benchmark and privacy sign-off. Mobile: take/choose photo (expo-image-picker, camera permission at use), upload, processing poll, line review (accept/edit/reject with proposal + confidence), accept adds only accepted lines; hidden unless `receipts.import.enabled` (D-187). Pending: upload of raw bytes needs a device check; not yet run on a device against a live API. |
| C2-C | Weekly plans and shopping list | Plans reserve proposed use without negative stock; shopping list via share sheet, copy and PDF | §4, D-081 | 5 | 🟡 API done: plans, soft reservations, list, text and PDF export (spec 007, D-120…D-123). Mobile: Plan tab (Mon–Sun week, slots, reservation lines, explicit "hold what's left" on 409 over_reservation, skip, cook with `meal_plan_item_id`), "Plan this" on Today and recipe, shopping lists (generate, manual items, tick = note, explicit add-to-kitchen, share text, save PDF) (D-181, D-182, D-183). Pending: not yet run on a device against a live API. |
| C2-D | Leftovers and recipe variants | Leftover batches with portions; household variants of a recipe | §4 | 3 | 🟡 leftover batches API done (spec 007, D-124). Mobile: leftovers list, keep from a cook, use-by reminder shown as a reminder, discard, log a portion to the diary (D-182). Pending: recipe variants; not yet run on a device against a live API. |
| C2-E | Private sharing pilot | Share a cook with chosen people (no public surface); measure shared cooks per household | Part 1b gate | 4 | ⬜ |
| C2-F | Exploration logging | With `personalization` consent, 1 of 5 slots sampled from the eligible top 20 with the propensity logged | D-051 | 2 | ⬜ |
| C2-G | Passkeys | Add passkey sign-in if supported on both platforms | D-020 | 1.5 | ⬜ |
| C2-H | Grocery partner discovery | Evaluate the Instacart Developer Platform and Canadian retailers against D-081 criteria; written verdict | gap 21 | 1 | ⬜ |
| C2-I | Social ADRs | ADR-13 projection, ADR-14 UGC tiers and rights, ADR-15 scale triggers accepted | Part 1b | 1.5 | ⬜ |
| C2-J | Trust & safety operations | Trust & safety lead and legal counsel engaged; community guidelines with a dietitian; CSAM runbook with counsel | gap 24, gap 13 | owner | ⬜ |
| C2-K | Branded foods | Better branded food coverage and weekly summaries if research shows the need | §4 | 2 | ⬜ |

---

## Phase 3 — Cooking community (Cycle 3)

**Gate to exit:** Redis/Valkey counters, the search-engine trigger, notification fan-out and the entitlement service in place; a validated grocery partner (Part 1b diagram).
**Staffing before public posting:** moderation vendor (7 days, 1 h SLA for CSAM, self-harm and threats), community manager, engineering on-call rotation (gap 24).

### E12 · Social foundation — 12 ew 🔒

| ID | Task | Deliverable and acceptance | Refs | Size | Status |
| --- | --- | --- | --- | --- | --- |
| E12-T01 | Public profiles and handles | `public_profiles`, reserved handles, change limits, private accounts, verification by staff; T30 | gap 9, D-061 | 2 | 🟡 API behind default-off switches (D-090, D-160); `specs/012-social-foundation`; T30 passes; staff-only verification (D-161). Pending: mobile UI, staging Mobile: opt-in profile setup (handle availability check, display name, bio, avatar via media pipeline, private toggle), profile view by handle, leave community (D-200, D-204). Pending: not yet run on a device against a live API. |
| E12-T02 | Social graph | Follows, follow requests, blocks (symmetric effect), mutes; household members suggested, never auto-followed; T40 | D-061 | 2.5 | 🟡 API behind default-off switches (D-090, D-160); follows, requests, symmetric blocks, mutes; T40 passes (D-162, D-165). Pending: household follow suggestions, mobile UI Mobile: follow/unfollow/request, follow-requests inbox, blocks and mutes lists with undo (D-202). Pending: not yet run on a device against a live API. |
| E12-T03 | Post a cook | `public_activities` with explicit per-post projection, macros hidden by default, tags needing acceptance; T27, T28, T29 | gap 8, D-060 | 3 | 🟡 API behind default-off switches (D-090, D-160); `public_activities` projection, macros opt-in, tags need acceptance; T27, T28, T29, T36 pass (D-163). Pending: photo posts wait for E14-T01, mobile UI Mobile: post a cook from history or the cook-done screen; caption ≤500, followers/public, "Show macros" off by default with explanation, photo through the media pipeline (checked before visible), household tags needing acceptance (D-204, D-205). Pending: not yet run on a device against a live API. |
| E12-T04 | Reactions and comments | With report/block/mute on every surface | FR-13 | 2 | 🟡 API behind default-off switches (D-090, D-160); reactions, one-level comments, async counters; report/block/mute on every surface tested (D-164, D-179). Pending: mobile UI Mobile: reactions (optimistic), one-level comments, delete own/on own post; the same Report/Mute/Block/Contact menu on posts, comments, profiles and recipes (D-202). Pending: not yet run on a device against a live API. |
| E12-T05 | Age gate and store rating | Year-of-birth screen, under-18 blocked (T38); updated store questionnaires | gap 14 | 1 | 🟡 Year-of-birth gate + 24 h install lockout done (T38, `identity/`). Pending: updated store questionnaires (manual) |
| E12-T06 | Social deletion semantics | Tombstones, counter recalculation, remix attribution; T39 | gap 15 | 1.5 | 🟡 API behind default-off switches (D-090, D-160); tombstones, counter recount, remix attribution, handle hold, 30-day purge; T39 passes (D-178) |
| E12-T07 | Daily pick and follower-only food updates | Eligible meal swap, private calorie summary, and sharing with no diary projection (CC-UX-1–2, CC-COM-1–3) | D-241, specs/019 | 2 | 🟡 Implemented and mobile-verified. Native device and database integration evidence required before release. |

### E13 · User-generated recipes and rights — 7 ew

| ID | Task | Deliverable and acceptance | Refs | Size | Status |
| --- | --- | --- | --- | --- | --- |
| E13-T01 | Recipe authoring | Free-text ingredient lines → parser with confidence; below 0.8 needs confirmation; unmapped → "nutrition incomplete" (T32) | gap 10 | 3 | 🟡 API behind `ugc.recipes.enabled`; `specs/013-ugc-rights`; deterministic parser, <0.8 confirm, unmapped ⇒ "Nutrition incomplete"; T32 passes (D-170, D-173). Pending: mobile UI Mobile: create/edit with free-text lines, parse preview, confirm low-confidence lines; nutrition "incomplete" until mapped (D-206). Pending: not yet run on a device against a live API. |
| E13-T02 | Trust tiers | Tiers 0–3 with automated Tier 2 checks; only Tier 3 is recommendable (T31) | gap 10, D-063 | 2 | 🟡 Tiers 0–3, Tier 2 sync + worker checks, Tier 3 staff-only (trigger); T31 passes (D-175). Pending: recommender opting in featured community recipes Mobile: tier picker 0–2 with automated-check results explained; Tier 3 shown as staff-only; remix with attribution; delete (D-206). Pending: not yet run on a device against a live API. |
| E13-T03 | Copyright handling | Licence in terms, `/legal/copyright` notices, hide on complete notice (T33), MinHash near-duplicate check, repeat-infringer rule | gap 11 | 2 | 🟡 `/v1/legal/copyright-notices`, hold on complete notice, MinHash ≥0.8 ⇒ review, repeat-infringer rule; T33 passes (D-166, D-169). Pending: licence text + DMCA/notice-and-notice with counsel |

### E14 · Media and safety — 8 ew 🔒

| ID | Task | Deliverable and acceptance | Refs | Size | Status |
| --- | --- | --- | --- | --- | --- |
| E14-T01 | Media pipeline | Quarantine upload → re-encode WebP 320/640/1080 → CSAM hash match → classifier → CDN; T34, T35 | gap 12, D-064, D-130…D-134 | 3 | 🟡 API, worker and T34/T35 tests done (specs/009). Open: a real CSAM provider adapter (none ⇒ nothing publishes), classifier, bucket/CDN provisioning, CSAM runbook with counsel |
| E14-T02 | Attestation enforced | Required on posting, commenting, following; T23 | gap 4, D-024 | 1 | ⬜ |
| E14-T03 | Diet-culture safety | Watch list (kept private), NEDIC interstitial, filtered results; T36, T37 | gap 13, D-063 | 1.5 | 🟡 Watch list from env/secret file (never committed), priority cases, NEDIC interstitial withholding results, filtered search; T36, T37 pass (D-167). Pending: dietitian-reviewed guideline, classifier signals Mobile: search via POST; NEDIC interstitial with call/visit actions before any results (D-207). Pending: not yet run on a device against a live API. |
| E14-T04 | Moderation tooling | Report queue, actions, appeals with SLA, audit; AI-assisted triage only, humans decide | §13, FR-13 | 2.5 | 🟡 Reports, one-case-per-target queue with SLAs, actions, appeals, rights decisions, all staff calls audited (`specs/014-safety-moderation`, D-168). Admin web: queue (status/priority/content-type filters, urgent first), case page from the snapshot only, reports, decisions and audit trail, confirmed actions with required note and Idempotency-Key; CSAM cases restricted in API and UI (D-220, D-221). Pending: escalate action needs owner definition (D-222), appeals and rights-notice screens in admin web, admin UI not yet exercised against a live API, AI triage (reorder only), moderation staffing Mobile: my moderation decisions and appeal flow; published contact link (D-202). Pending: not yet run on a device against a live API. |

### E15 · Social at scale — 10 ew

| ID | Task | Deliverable and acceptance | Refs | Size | Status |
| --- | --- | --- | --- | --- | --- |
| E15-T01 | Following feed | Chronological fan-out-on-read, keyset pagination, async counters; T41; empty-feed "Cooked this week" | gap 16, gap 23, D-062 | 3 | 🟡 Fan-out-on-read following feed, keyset cursor, async counters, "Cooked this week", For You behind switch; T40, T41 pass (`specs/015-feed-notifications`, D-174, D-177). Pending: mobile UI Mobile: Community tab with Following feed (keyset pages merged without duplicates, pull-to-refresh, "Show more" button), cold-start "Cooked this week", For You when switched on (D-200, D-203). Pending: not yet run on a device against a live API. |
| E15-T02 | Notification fan-out | `notifications` with 15-minute grouping, per-kind/channel preferences, 5 pushes/day cap; T43 | gap 18, D-035 | 2.5 | 🟡 `notifications` with 15-min grouping, per-kind prefs, 5 pushes/day, quiet-hour deferral, Expo push without nutrition text; T43 passes (D-171, D-172). Pending: weekly email digest Mobile: grouped inbox localized from kind + names, mark read / mark all, per-kind in-app/push preferences; no nutrition in text (D-207). Pending: not yet run on a device against a live API. |
| E15-T03 | Search upgrade | Typesense/Meilisearch self-hosted in-region when the gap 17 trigger fires; outbox-fed; T42 | gap 17 | 2.5 | ⬜ |
| E15-T04 | Valkey counters and scale triggers | Counters to Valkey with 10 s flush; ADR-15 triggers wired to alerts | gap 16, gap 25 | 2 | ⬜ |
| C3-S | Subscription experiment | Validate willingness to pay before Cycle 4 billing | §4, O-008 | 1 | ⬜ |

### E19 · Social circle — 22 ew (PRD Part 2, D-242…D-247)

| ID | Task | Deliverable and acceptance | Refs | Size | Status |
| --- | --- | --- | --- | --- | --- |
| E19-T01 | Share button + audience picker | One Share entry (Snap / What I'm cooking / Gathering / Import reel); Circle / Friends / Public with Friends default; preview before post; T54, T55 | FR-14, D-242 | 3 | 🟡 release 1 built (reel import entry deferred to E19-T07) |
| E19-T02 | What I'm cooking | Plan/today-pick suggestions, edited and confirmed before sharing; manual dishes; T53 | FR-14, D-242 | 2 | ✅ built, behind switch |
| E19-T03 | Circles | Invite-only groups, roles, single-use links, circle feed, leave/remove; T56, T57 | FR-15, D-243 | 4 | ✅ built, behind switch |
| E19-T04 | Gatherings | Date/time/place, RSVP + waitlist, who-brings-what, host-only dietary notes, address release + purge, E18 thread; T58, T59 | FR-16, D-244 | 4 | ✅ built, behind switch |
| E19-T05 | Home pop-ups | Pop-up type, verified hosts, attestation, neighbourhood-only public list, request-to-join, report pause; T60, T61 | FR-17, D-245 | 3 | ⬜ (counsel review first) |
| E19-T06 | Discovery feed | Full-screen swipe feed with button alternatives; deterministic eligibility, then taste/pantry/social ranking; T62 | FR-18, D-246 | 3 | ⬜ |
| E19-T07 | Reel import | Share-sheet/paste link, typed caption + ingredients through the UGC parser, private credited card, optional oEmbed; T63, T64 | FR-19, D-247 | 2 | ⬜ (Meta terms review first) |
| E19-T08 | Usability for every age | 48 pt targets app-wide, plain-language steps, tests with 60+ and 18–25 participants | PRD Part 2 | 1 | 🟡 48 pt targets and plain language in new screens; age-group testing pending |

---

## Phase 4 — Chat and commerce (Cycle 4)

**Gate to exit:** consent-filtered warehouse, model registry, shadow serving, and credible lift over the deterministic ranker (feeds Cycle 5).

### E18 · Chat — 10 ew 🔒

| ID | Task | Deliverable and acceptance | Refs | Size | Status |
| --- | --- | --- | --- | --- | --- |
| E18-T01 | Chat data model | `conversations`, `conversation_members`, `messages`, `message_reports`; RLS by membership; retention job (12 months) | D-070, D-071 | 2 | 🟡 API behind `chat.enabled` (default off); `specs/018-chat`; migration 0014, member-only RLS, 12-month retention job (D-196, D-197). Mobile UI built behind the switch: inbox, threads, new DM/group, details (D-230 to D-234). Pending: chat photos need an availability signal from the API (D-230) |
| E18-T02 | Realtime delivery | Supabase Realtime private channels authorized by RLS; reconnect, ordering, read receipts | D-070 | 2.5 | 🟡 API behind `chat.enabled` (default off); `specs/018-chat`; private `chat:<id>` broadcasts authorized by `chat_rt.can_receive`, ids-only events after commit, keyset history, read receipts (D-190, D-191). Mobile polls while focused instead of subscribing (D-231). Pending: verify the Realtime policy on staging, then subscribe on mobile |
| E18-T03 | Eligibility and limits | DMs only between mutual follows or household members; groups ≤ 10; first-message rate limits; attestation required | D-071, D-024 | 1.5 | 🟡 API behind `chat.enabled` (default off); `specs/018-chat`; mutual follows or household for DMs, groups ≤10 from mutual follows, first-message limit, attestation (D-192, D-194) |
| E18-T04 | Safety in chat | Report with 10 surrounding messages, block ends the conversation, images through the media pipeline, links as plain text | D-071, gap 22 | 2 | 🟡 API behind `chat.enabled` (default off); `specs/018-chat`; report with 10 surrounding messages into a case, block ends DM, private member-only attachments (D-193, D-199). Mobile: report on every message, block and mute per person, leave group, neutral placeholders (D-233). Pending: privacy-policy wording (no E2EE in v1); block for people without a public handle (D-233) |
| E18-T05 | Chat push | "New message from …" without body by default; opt-in previews | D-071 | 1 | 🟡 API behind `chat.enabled` (default off); `specs/018-chat`; "New message from …" without body; opt-in previews; caps and quiet hours (D-195) |
| E18-T06 | Chat scale trigger | Alerting on Realtime connection limits; documented migration path to a managed provider | gap 25 | 1 | 🟡 API behind `chat.enabled` (default off); `specs/018-chat`; `chat.realtime.estimated_peak_connections` metric, hourly `chat.scale_trigger` log alert, admin endpoint (D-198). Pending: wire the alert in observability |

### E17 · Monetisation and grocery — 9 ew

| ID | Task | Deliverable and acceptance | Refs | Size | Status |
| --- | --- | --- | --- | --- | --- |
| E17-T01 | Household subscriptions | RevenueCat SDK, `subscription_entitlements`, deduplicated webhooks into `billing_events`; refund removes access within 5 min (T45) | gap 20, D-080, D-135…D-137 | 4 | 🟡 Server side done (migration 0009, webhook, entitlement read, T45 test; specs/010). Open: mobile RevenueCat SDK and paywall, leave/renewal notice UI |
| E17-T02 | Grocery handoff | Partner integration from C2-H, labelled affiliate links, never a ranking feature | D-081 | 4 | ⬜ |
| E17-T03 | Billing operations | Refund and store-dispute runbooks; support role | gap 24 | 1 | ⬜ |

### C4-H · Health integrations — 3 ew

| ID | Task | Deliverable and acceptance | Refs | Size | Status |
| --- | --- | --- | --- | --- | --- |
| C4-H1 | Apple Health / Health Connect | Write logged intake only, after a privacy review and explicit opt-in; no reading of body data | §4 | 3 | ⬜ |

---

## Phase 5 — Proprietary intelligence (Cycle 5)

**Entry evidence (§4):** lawful consented labels, sufficient repeat usage, held-out evaluation, deletion lineage and measurable benefit over the baseline. No fixed date.

### E16 · Data and learning — 16 ew 🔒

| ID | Task | Deliverable and acceptance | Refs | Size | Status |
| --- | --- | --- | --- | --- | --- |
| E16-T01 | Warehouse | Nightly pseudonymised export of impressions, feedback and cooks to an in-region warehouse; consent joins on every view | gap 19 | 3 | ⬜ |
| E16-T02 | Feature definitions | dbt models shared by offline training and online serving; dataset versions and `dataset_lineage` | gap 19 | 3 | ⬜ |
| E16-T03 | Learning-to-rank model | LightGBM LambdaRank on the deterministic candidate set; graded labels; build fails on any non-consented row (T44) | D-051 | 3 | ⬜ |
| E16-T04 | Offline evaluation | Household/time split; NDCG@5, cook-rate; inverse-propensity estimates from C2-F logs; zero restriction violations | D-051 | 2 | ⬜ |
| E16-T05 | Shadow → A/B → default | In-process model serving, MLflow registry, shadow logging, flagged A/B, promotion only on credible lift | gap 19, D-051 | 3 | ⬜ |
| E16-T06 | Similar recipes | Embeddings in pgvector for "recipes like this" and as features | D-052 | 2 | ⬜ |

---

## Continuous workstreams (every cycle)

| Area | Recurring work | Cadence |
| --- | --- | --- |
| Privacy and security | Privacy-reviewer pass on 🔒 PRs; dependency updates; quarterly privacy/content/security review | Per PR / quarterly |
| Content | New reviewed recipes; rights expiry; CNF/FDC release checks (monthly job opens a review task) | Monthly |
| Platform upgrades | Expo SDK, React Native, Next.js and Python upgrades on a branch with full `make verify` | Each SDK release |
| Localization | fr-CA strings kept complete if Quebec is in scope (O-001) | Per feature |
| Accessibility | Screen reader and large-text pass on every new screen | Per feature |
| Decisions | Every non-trivial choice logged in `decisions.md`; ADR for anything in §22 or that changes a constitution principle | Per decision |
| Operations | Restore drill, on-call handover, cost review (AI, media, egress) | Quarterly |
