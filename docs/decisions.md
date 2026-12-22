# CookCircle — Decision log

The running record of every product and architecture decision. Newest entries are appended at the bottom of each section; nothing is deleted. A decision that changes is marked **Superseded by D-xxx** and the new entry explains why.

- **Accepted**: in force; build against it.
- **Proposed**: the architect's recommendation; build may start, but the named owner must confirm before the trigger date.
- **Open**: needs a product-owner decision before dependent work starts.
- **Superseded**: replaced; kept for history.

Big decisions also get a full ADR in `docs/architecture/adr-NNNN-*.md` (alternatives, consequences, revisit trigger). This log is the index and the short form. Changing a constitution principle needs an ADR and the human owner's approval (`.specify/memory/constitution.md`).

Sources: PRD v0.1 (`docs/requirements.md`, sections cited as §n), the Scaling Gaps & Dev Setup Guide (appendices in the same file, cited as "gap n"), and working sessions.

---

## Template

```
### D-NNN — Title
Status · Date · Owner · Area · ADR (if any)
Context: why a decision was needed.
Decision: what we chose.
Alternatives: what we rejected and why.
Consequences: what this commits us to.
Revisit when: the measurable trigger that reopens it.
```

---

## 1. Foundation and tooling

### D-001 — Monorepo with pnpm workspaces and uv
Accepted · 2026-10-07 · Architect · Tooling
Context: mobile, admin web, API and a generated client must change together (§20).
Decision: one repo. `apps/*` and `packages/*` are pnpm workspaces; `services/api` is a uv project. A root Makefile is the single command surface for humans, CI and agents.
Alternatives: polyrepo (contract drift, harder agent context); Nx/Turborepo (more tooling than 2–4 devs need now).
Consequences: one CI pipeline; `make verify` must stay fast.
Revisit when: CI exceeds 15 minutes, or a team owns a service independently.

### D-002 — Pinned toolchain
Accepted · 2026-10-07 · Architect · Tooling
Decision: Node 24 (`.nvmrc`), pnpm 10, Python 3.13 (`.python-version`), Expo SDK 57 (React Native 0.86, React 19.2), Next.js 16, JDK 17, Postgres 17 in tests.
Revisit when: an Expo SDK release, quarterly.

### D-003 — Homebrew OpenJDK 17 instead of Azul Zulu
Accepted · 2026-10-07 · Architect · Tooling
Context: the Zulu cask needs an interactive sudo password.
Decision: `brew install openjdk@17`; `JAVA_HOME` points at it. Both are JDK 17 for Android Gradle builds.
Revisit when: an Android build fails on a JDK vendor difference.

### D-004 — Docker Desktop, not OrbStack
Accepted · 2026-10-07 · Architect · Tooling
Decision: use the already-installed Docker Desktop for the Supabase local stack and testcontainers.

### D-005 — Spec Kit is the feature workflow
Accepted · 2026-10-07 · Architect · Process
Decision: features go through `/speckit-specify → clarify → plan → checklist → tasks → analyze → implement → converge`. Specs live in `specs/NNN-*` and cite FR/T IDs. Infrastructure chores (bootstrap) skip specs.
Consequences: the guide's `implement-fr` skill was not created.

### D-006 — TypeScript 6 for the generated API client
Accepted · 2026-10-10 · Architect · Tooling
Context: TypeScript 7 (native compiler) removed the JS compiler API that `@hey-api/openapi-ts` uses; generation crashed.
Decision: `packages/api-client` pins `typescript@~6.0`, matching the mobile app. Admin stays on its scaffolded TypeScript 5.
Revisit when: hey-api supports TypeScript 7.

### D-007 — Typecheck runs framework type generation first
Accepted · 2026-10-10 · Architect · Tooling
Decision: mobile commits `src/types/expo.d.ts` (instead of the gitignored `expo-env.d.ts`); admin runs `next typegen && tsc --noEmit`. CI then typechecks without a dev server.

### D-008 — Prettier style follows the Expo template
Accepted · 2026-10-10 · Architect · Tooling
Decision: root `.prettierrc`: single quotes, print width 100, `bracketSameLine`. The Claude Code format hook applies it on every edit.

---

## 2. Platform and data

### D-010 — Keep Supabase for Auth and Storage; treat the database as plain Postgres
Accepted · 2026-10-10 · Product owner + Architect · Platform
Context: asked whether plain PostgreSQL could replace Supabase.
Decision: Supabase provides Auth (Apple, Google, email OTP, JWT/JWKS), private Storage with signed URLs, Canadian-region Postgres and later Realtime. The API uses Postgres only through SQLAlchemy/Alembic in a private `app` schema, with RLS keyed on a transaction-local user id, never `auth.uid()` or the generated REST API.
Alternatives: plain Postgres + Auth0/Clerk/Cognito + S3/Blob (three vendors and three residency reviews; auth is the riskiest piece to rebuild).
Consequences: the database can move to Azure/AWS Postgres later without code changes; auth and storage would need a replacement plan.
Revisit when: privacy review rejects Supabase Auth data flows, or a single-cloud mandate.

### D-011 — Device-only storage for the pre-auth prototype
Accepted · 2026-10-10 · Product owner · Mobile
Context: the owner chose to build the core UI before sign-in exists.
Decision: preferences, targets, pantry and cook history live on the device (Zustand persisted to `expo-sqlite/kv-store`). Nothing goes to the server, analytics or logs.
Consequences: when E02 ships, the first sign-in offers to import device data into the account once, with explicit confirmation, then clears the local copy (task E02-T07).
Revisit when: E02 identity ships (planned), which supersedes this.

### D-012 — Core UI before authentication; Spec Kit skipped for that feature
Accepted · 2026-10-10 · Product owner · Process
Decision: the core kitchen UI was built directly. A retrospective spec `specs/000-core-kitchen-prototype` is to be backfilled (task P0-T05) so it is traceable.

### D-013 — Starter catalog and draft recipes are in-house, with nutrition unknown
Accepted · 2026-10-10 · Architect · Content
Decision: 63 starter ingredients and 18 draft recipes across Indian, American and Canadian cooking are written in-house and labelled "draft, not yet reviewed". They carry no nutrition values; the app shows "—" until the reviewed CNF/FDC import (§8, Part 1d).
Consequences: every draft recipe needs editor and cultural review before launch (E03).
Revisit when: the E03 catalog publishes; drafts are replaced or reviewed.

### D-014 — Indian, American and Canadian cuisines first
Accepted · 2026-10-10 · Product owner · Product
Decision: catalog, aliases (jeera, haldi, dahi, atta, chana), diet patterns and recipes prioritize these three. Launch target is still ~150 reviewed recipes (A09), with at least 40 per cuisine.
Revisit when: pilot no-match data shows another cuisine above 10% of searches.

### D-015 — Diet model: patterns, exclusions and allergens are hard filters
Accepted · 2026-10-10 · Architect · Domain
Decision:
- Patterns: none, vegetarian, eggetarian, vegan, Jain (excludes root vegetables), pescatarian.
- Exclusions: no beef, no pork, halal. Halal excludes pork and shows a "use halal-certified meat" note instead of assuming certification.
- Allergens: the Health Canada priority list.
- A recipe with any blocked ingredient is never a candidate (§13, FR-05). Packaged ingredients trigger a "check labels" note when allergies are set (A11: no certified allergen safety claim).
Revisit when: a dietitian review (E03) or a reported miss.

### D-016 — Unknown stock stays unknown; no guessed conversions
Accepted · 2026-10-10 · Architect · Domain
Decision: a pantry item without an amount, or in a different unit from the recipe, is "check amount", never "have". At cook confirmation it becomes "verify remaining" and is not deducted. A shortfall is shown for review and set to 0 only on confirmation. Undo is a compensating change (FR-03, FR-07, FR-08).

### D-017 — Prototype ranking v0 differs from the PRD weights
Accepted · 2026-10-10 · Architect · Recommendations
Context: the PRD scoring (§13: pantry 30%, use-soon 20%, macro fit 25%, taste 15%, time 10%) needs nutrition and dates the prototype lacks.
Decision: v0 = pantry coverage + cuisine match − spice over preference − unknown-amount penalty, with at most 2 results per cuisine, top 5.
Consequences: E05 replaces it with the PRD weights once nutrition snapshots and use-soon dates exist.
Revisit when: E05 starts (planned).

### D-018 — Localization from day one: en-CA ships, fr-CA falls back
Accepted · 2026-10-10 · Architect · Mobile
Decision: i18next + expo-localization; all UI strings in `src/i18n/en-CA.json`; `fr-CA.json` exists and falls back to English per key (gap 7).
Consequences: CI check for missing keys arrives with E11; full French is required only if Quebec is in the pilot (O-001).

---

## 3. Identity, SSO and authorization

### D-020 — Consumer sign-in: Apple, Google and email one-time code via Supabase Auth
Proposed · 2026-10-15 · Architect · Identity · ADR-0011 to write
Context: FR-01 requires native sign-in on iOS and Android from launch. Apple requires Sign in with Apple whenever another third-party login is offered.
Decision:
- iOS: `expo-apple-authentication` (native sheet) → `supabase.auth.signInWithIdToken({ provider: 'apple', token, nonce })` with a hashed nonce.
- Android and iOS: native Google Sign-In (`@react-native-google-signin/google-signin`) → `signInWithIdToken({ provider: 'google' })`. No web-view OAuth.
- Email: 6-digit one-time code (not a magic link, so it works across devices), rate-limited per gap 3 (`auth.otp.send`, 5 per 15 minutes).
- Passwords: not offered.
- Passkeys: planned for Cycle 2 once Supabase support is confirmed on both platforms.
- Tokens: access token about 1 hour, rotating refresh token, both in `expo-secure-store`. Sign-out revokes the refresh token and purges caches.
Alternatives: Auth0/Clerk (another processor); web-view OAuth (worse UX, App Store friction); passwords (support burden, breach risk).
Revisit when: Supabase Auth residency fails review, or passkey support lands.

### D-021 — API token verification with asymmetric JWT signing keys
Proposed · 2026-10-15 · Architect · Identity
Decision: Supabase project uses asymmetric signing keys (ES256). FastAPI verifies signature via cached JWKS, algorithm allow-list, issuer, audience `authenticated`, expiry, and a user-state check (not deleted, not suspended). A body-supplied `user_id` is always ignored (T12). The JWKS cache refreshes on unknown `kid`.
Alternatives: shared HS256 secret (secret sprawl across services, no rotation story).

### D-022 — Database authorization: RLS plus domain checks, non-owner API role
Accepted · 2026-10-07 · Architect · Identity · §10
Decision: the API connects as `cookcircle_api` (not owner, no `BYPASSRLS`). Each transaction runs `set_config('app.user_id', …, true)` and `app.household_id`. RLS policies on every `app` table enforce owner and household scope; domain services check permissions too. Migrations use a separate owner role. Pooling is transaction-mode, so the transaction-local setting cannot leak between requests.

### D-023 — Staff SSO and MFA for the admin app
Proposed · 2026-10-15 · Architect · Identity
Context: FR-12 requires staff MFA and role separation; the admin app also serves public pages.
Decision:
- Staff sign in to `apps/admin` through Supabase Auth with Google Workspace OIDC (company domain only), plus mandatory TOTP MFA (`aal2` required on every admin route).
- Roles live in `app.staff_roles` (editor, nutrition_reviewer, support, trust_safety, admin); every privileged action writes `audit_events`.
- `/admin/*` additionally sits behind Cloudflare Access (zero trust) in staging and production.
- Public pages (`/r/*`, `/legal/*`, deletion request) need no login.
Alternatives: a separate IdP like Okta (cost, overkill for under 20 staff); SAML (not needed).
Revisit when: staff exceed 25 people or an enterprise customer requires SAML.

### D-024 — Device attestation is log-only in MVP, enforced in Cycle 3
Accepted · 2026-10-07 · Architect · Security · gap 4
Decision: App Attest / Play Integrity verified server-side; MVP records verdicts at sign-up; Cycle 3 requires it for posting, commenting, following and DMs. Failing devices get tighter limits, not a CAPTCHA.

---

## 4. Infrastructure and network

### D-030 — Cloud: AWS ca-central-1, co-located with Supabase
Proposed · 2026-10-15 · Architect · Infrastructure · supersedes the PRD's Azure candidate (§18) if confirmed
Context: the PRD named Azure Container Apps (Canada Central, Toronto) as a candidate. Supabase's Canadian region runs on AWS ca-central-1 (Montréal). Every API request makes several database round trips, so cross-cloud latency (roughly 8–12 ms per round trip) would multiply.
Decision: run the API, worker and admin/public web on AWS ECS Fargate in ca-central-1, in the same region as the Supabase project. Infrastructure as code with Terraform in `infra/`. Separate AWS accounts for dev, staging and prod under AWS Organizations.
Alternatives: Azure Container Apps (team familiarity, but cross-cloud database path); Vercel for Next.js (another processor, US-hosted functions by default); Fly.io (no Canadian region guarantee).
Consequences: one cloud bill besides Supabase; SES, SQS, S3 and Secrets Manager stay in-region.
Revisit when: a measured p95 shows the network is not a factor, or the team standardizes on Azure.

### D-031 — Network topology
Proposed · 2026-10-15 · Architect · Infrastructure
Decision (per environment):
- **VPC** `10.20.0.0/16` (staging `10.30.0.0/16`, dev `10.40.0.0/16`) across 2 AZs. Public subnets hold only the ALB and NAT gateways; ECS tasks run in private subnets with no public IPs.
- **Edge**: Cloudflare in front of everything (DNS, TLS, WAF, bot management, edge rate limits, cache for public pages and media). The ALB accepts only Cloudflare traffic via Authenticated Origin Pulls plus a security group restricted to Cloudflare ranges.
- **Hostnames** (placeholder domain `cookcircle.app`): `api.` → API; `cookcircle.app` → Next.js public pages and `/.well-known/*` deep-link files; `admin.` → admin behind Cloudflare Access; `media.` → CDN for published images.
- **Database path**: API and worker → Supabase Supavisor pooler over TLS (`sslmode=verify-full`). Supabase network restrictions allow only the NAT gateway elastic IPs. Use AWS PrivateLink instead if the Supabase plan offers it.
- **Egress**: through NAT only. The worker's outbound calls (AI providers, Expo push, nutrition sources) are listed in the threat model; there are no inbound webhooks except RevenueCat and Supabase Auth hooks, which are verified by signature.
- **Secrets** in AWS Secrets Manager, injected as ECS secrets; never in images or EAS public env.
- **Mobile → API**: HTTPS only, certificate validation by OS; no certificate pinning in MVP (it breaks on rotation), revisit in Cycle 3.
Revisit when: an SLO miss traced to the network path, or a PrivateLink option.

### D-032 — Background work: Postgres job table first, SQS later
Accepted · 2026-10-07 · Architect · Infrastructure · §10, gap 25
Decision: `app.jobs` with `FOR UPDATE SKIP LOCKED` leases, retries and a dead-letter state; the outbox is written in the same transaction as the domain event. The worker runs from the API image.
Revisit when: above 500 jobs/s, or lock contention on `jobs` (then SQS).

### D-033 — Rate limiting: Postgres fixed windows behind an interface
Accepted · 2026-10-07 · Architect · Infrastructure · gap 3
Decision: limits per the gap 3 table; `RateLimiter` interface; Cloudflare edge limits in front.
Revisit when: limiter writes above 200/s sustained, or p95 above 5 ms (then Valkey).

### D-034 — Observability
Proposed · 2026-10-15 · Architect · Operations
Decision: OpenTelemetry in API and worker → AWS CloudWatch/X-Ray in-region for traces and metrics; Sentry for crashes and errors in mobile, API and admin with PII scrubbing on and request bodies off. Dashboards and alerts per §18; every alert has an owner and a runbook.
Alternatives: Grafana Cloud or Datadog (more capable, but another non-Canadian processor of telemetry).
Revisit when: CloudWatch costs or query limits slow incident response.

### D-035 — Email and push
Proposed · 2026-10-15 · Architect · Infrastructure
Decision: transactional email via Amazon SES (ca-central-1), with a custom SMTP configured in Supabase Auth so OTP emails also go through SES. Push via Expo Push Service with receipt checks (gap 18). Lock-screen text never contains nutrition (§16).

### D-036 — Environments and releases
Accepted · 2026-10-07 · Architect · Operations · §18
Decision: local (Supabase CLI) → dev → staging (synthetic data only) → prod. PR: lint, types, tests, contract diff, scans. Main: build image, additive migration on staging, deploy, Maestro smoke on an EAS staging build. Production rollout and store submission need human approval. Expand/backfill/contract migrations only.

---

## 5. Product analytics, flags and experiments

### D-040 — Analytics: PostHog, server-side for authoritative events
Accepted (tool) / Open (hosting) · 2026-10-07 · Architect · gap 1, ADR-11
Decision: PostHog with the gap 1 event catalog; identity is `HMAC(user_id, salt)`; no nutrient, ingredient, diary, receipt or free text in any event; every event names a consent purpose and is dropped if not granted.
Open: PostHog Cloud has no Canadian region. Either get privacy sign-off for US/EU processing of pseudonymous events, or self-host. Self-hosting PostHog (ClickHouse, Kafka) is heavy for 2–4 developers, so the recommendation is Cloud with sign-off. See O-005.

### D-041 — Kill switches in Postgres, rollouts in PostHog flags
Accepted · 2026-10-07 · Architect · gap 2, ADR-12
Decision: `app.feature_switches` (`<area>.<feature>.enabled`), cached 30 s, served via `/v1/config`, audited. Experiments and staged rollouts use PostHog flags. Kill switches must work with PostHog down (T21).

---

## 6. Recommendations and machine learning

### D-050 — The safety boundary is deterministic, forever
Accepted · 2026-10-07 · Architect · AI · §13, constitution IV
Decision: allergies, exclusions, permissions, stock locks, nutrition maths and candidate eligibility are computed in code. Models only re-rank or explain an already-eligible set and may never add candidates, ingredients or nutrients. Every AI path has a deterministic fallback and a kill switch.

### D-051 — Ranker roadmap: deterministic → logged exploration → learning to rank
Proposed · 2026-10-15 · Architect · AI · ADR-0008 to update
Decision, by stage:
1. **MVP (E05)**: deterministic scorer with the PRD §13 weights. Unknown components are disabled and reweighted, never scored as perfect. Server-side, cached by pantry revision, targets revision, constraints and catalog version.
2. **Cycle 2 (E16 prep)**: with `personalization` consent, one of the five slots becomes an exploration slot sampled from the eligible top 20, with its propensity logged. Without this, Cycle 5 models learn only from what the old ranker chose to show (position and selection bias), and offline evaluation is untrustworthy.
3. **Cycle 5 (E16)**: a LightGBM LambdaRank model over the deterministic candidate set. Labels per impression: cooked 3, saved 2, opened detail 1, shown 0. Skips are weak negatives; hides are excluded from positives. Features: coverage, use-soon, macro fit, cuisine and category affinity, time, novelty and recency, household-level history. Never raw intake. Train only on `model_training` consent (T44).
4. **Evaluation**: split by household and time; NDCG@5 and cook-rate; inverse-propensity-weighted estimates from the exploration logs; zero restriction violations as a hard gate.
5. **Release**: shadow mode (log both, show deterministic) → flagged A/B → default, only on credible cook-rate lift (gap 19).
6. **Serving**: the model file is loaded in-process by the API (gap 19 step 5). A separate inference service only if it needs a GPU or adds over 200 ms (gap 25).
Alternatives: LLM ranking (costly, slow, hard to evaluate); deep two-tower models (needs far more data than a pilot produces); collaborative filtering alone (cold-start problem with a 150-recipe catalog).
Revisit when: more than 50,000 consented impressions, or the catalog exceeds 2,000 recipes (consider a two-tower retrieval stage).

### D-052 — "Recipes like this" via embeddings in pgvector (Cycle 5)
Proposed · 2026-10-15 · Architect · AI
Decision: recipe embeddings from ingredient vectors plus title and step text, stored in pgvector; used for "similar recipes" and as ranking features. No separate vector database (constitution IX).

### D-053 — LLM use: explanations first, receipts in Cycle 2, behind typed interfaces
Proposed · 2026-10-15 · Architect · AI · §13
Decision:
- `Explainer.explain(facts)`: template text first. An optional LLM paraphrase uses only the supplied facts, has a 3 s deadline and is validated for claims not in the facts (numbers, ingredients). The first candidate is Claude Haiku 4.5 (`claude-haiku-4-5-20251001`) for latency and cost.
- `ReceiptExtractor.extract(asset)` (Cycle 2): a vision LLM produces candidates; the user always confirms. Benchmark Claude Sonnet 5.5 against a dedicated OCR pipeline, alongside the PRD's Jev and Qwen candidates.
- No personal intake, targets or receipt text in prompts beyond what the task needs; per-user quota (gap 3) and a kill switch for each task.
- Provider selection is settled by the Cycle 0 benchmark (P0-T08); this entry records the starting candidates, not a contract.
Revisit when: the benchmark results come in, or provider terms change on data retention.

---

## 7. Social network (Cycle 3)

### D-060 — Public posts are explicit projections of private cooks
Accepted · 2026-10-07 · Architect · Social · gap 8, ADR-13
Decision: `public_activities` is authored per post and may reference a cook event; nothing is auto-published; macros are hidden unless opted in per post; pantry, household name or size and intake are never exposed. Household members appear only via accepted tags.

### D-061 — Social graph model
Proposed · 2026-10-15 · Architect · Social
Decision:
- Directed follows (`follows(follower_id, followee_id)`), not mutual friendship. Private accounts require a follow request (`follow_requests`, gap 9).
- `blocks` are symmetric in effect: neither side sees the other's content, comments or profile, and a block removes existing follows both ways in one transaction (T40).
- `mutes` are one-way and invisible.
- Household members are suggested as follows, never auto-followed.
- No contact-book upload in v1 (gap 23).
- Handles: case-insensitive `citext`, 3–24 characters, a reserved list, one change per 30 days, and the old handle is held for 14 days (T30).
Revisit when: research shows people want mutual "friends" for DMs; chat already uses mutual follows (D-071).

### D-062 — Feed: chronological fan-out-on-read first
Accepted · 2026-10-07 · Architect · Social · gap 16
Decision: keyset pagination on `(created_at, id)`; counters updated asynchronously from the outbox.
Revisit when: feed p95 above 300 ms or above 30% of database CPU (then materialized `feed_items` for authors under 10,000 followers, Valkey counters).

### D-063 — UGC trust tiers and diet-safety policy
Accepted · 2026-10-07 · Architect · Social · gaps 10, 13, ADR-14
Decision: tiers 0–3 (private, followers, public community, featured); only Tier 3 enters recommendations (T31). Macros are hidden on public posts by default; no calorie leaderboards or "lowest calorie" sort; a watch-list interstitial with NEDIC resources.

### D-064 — Media pipeline with CSAM scanning before visibility
Accepted · 2026-10-07 · Architect · Trust & safety · gap 12
Decision: quarantine bucket → worker re-encodes to WebP (strips EXIF/GPS) → hash matching (PhotoDNA, Thorn Safer or Cloudflare CSAM scanning) → classifier → public bucket behind the CDN. No video until justified.

---

## 8. Chat (Cycle 4)

### D-070 — Chat stays in our stack: Postgres plus Supabase Realtime
Accepted · 2026-10-07 · Architect · Chat · gap 22
Decision: messages stored in Postgres (`conversations`, `conversation_members`, `messages`, `message_reports`); delivery via Supabase Realtime private channels authorized by RLS; same Canadian region, so no new processor sees private messages.

### D-071 — Chat scope and safety rules
Proposed · 2026-10-15 · Architect · Chat
Decision:
- DMs only between mutual follows or members of the same household; no message requests from strangers in v1; group chats up to 10 people, created only from mutual follows.
- No end-to-end encryption in v1, stated plainly in the privacy policy, so reported messages can be reviewed. Encryption at rest is provided by the database.
- Report-in-chat sends the message plus up to 10 surrounding messages to moderation; a block ends the conversation for both sides.
- Retention: 12 months (proposed), then deletion; deleted accounts show "Deleted user".
- Push: "New message from Maya" with no message body on the lock screen by default; the user can opt in to previews.
- Images use the gap 12 pipeline; first-message rate limits; links are rendered as plain text until URL scanning exists.
Revisit when: concurrent connections approach the Realtime plan limit (then a managed chat provider, gap 25), or demand for E2EE.

---

## 9. Monetisation and commerce

### D-080 — Subscriptions via RevenueCat, entitlement per household
Accepted · 2026-10-07 · Architect · Commerce · gap 20
Decision: RevenueCat for store purchases; our server is the source of truth (`subscription_entitlements`); webhooks are deduplicated into `billing_events`; any adult member can buy; it covers the household.

### D-081 — Grocery: always-working shopping list; partners only after validation
Accepted · 2026-10-07 · Product owner · Commerce · gap 21
Decision: the shopping list (share sheet, copy, PDF) ships regardless; evaluate the Instacart Developer Platform in Cycle 2; affiliate revenue is never a ranking feature; affiliate links are labelled; no retailer credentials are stored.

---

## 10. Open decisions (product owner)

| ID | Question | Why it matters | Needed by |
| --- | --- | --- | --- |
| O-001 | Is Quebec in the pilot? | If yes: complete fr-CA at launch and a Law 25 privacy impact assessment | Before E11 |
| O-002 | Launch countries: Canada only, or also the US? | US adds COPPA/state privacy laws, a DMCA agent, NCMEC reporting | Before Cycle 1 store submission |
| O-003 | Confirm AWS ca-central-1 over Azure (D-030) | Shapes Terraform, networking and the on-call skill set | Before E08 starts |
| O-004 | Pilot operating budget (cloud, Supabase plan, AI, Sentry, PostHog) | Sizes the Supabase plan (PITR/backups), the NAT and AI quotas | Before E08 |
| O-005 | PostHog Cloud (US/EU) with privacy sign-off, or self-host in Canada? | Analytics must collect 8+ weeks before the Cycle 3 gate | Before E10 |
| O-006 | Who owns the catalog and nutrition review (an in-house editor, a contracted dietitian)? | 150 reviewed recipes are on the critical path (A09) | Now |
| O-007 | Brand domain (the `cookcircle.app` placeholder) | Universal links, email sender, store listings | Before E07 |
| O-008 | Subscription price and what is premium | Required before the Cycle 3 subscription experiment | Cycle 2 end |

---

## 11. Full local build (2026-10-15)

Context: the owner asked to implement every task that can run locally, leave cloud resources out (configured later through `.env` or secret files), follow Apple and security guidance, and design recommendations "like Instagram and Netflix".

### D-090 — Build every local task now; cloud provisioning stays out
Accepted · 2026-10-15 · Product owner · Process
Decision: implement the backend, mobile app, admin web, worker, ML pipeline and Cycles 2–5 features so they run locally (Supabase CLI, Docker, simulators). Terraform/AWS (E08-T01…T03) and store submission stay as tasks. This deliberately builds ahead of the cycle gates in §4. Features from later cycles ship **behind kill switches that default to off** (`social.*`, `chat.*`, `billing.*`, `receipts.*`, `ml.ranker.*`) so the gates still control what users see.
Consequences: constitution IX ("build only what the task list schedules") is satisfied because the owner rescheduled the task list; gates now govern enablement, not code existence.

### D-091 — Every external service is optional and configured from the environment or secret files
Accepted · 2026-10-15 · Architect · Security
Decision: all credentials load through `pydantic-settings` from environment variables, `services/api/.env`, or one file per secret in `COOKCIRCLE_SECRETS_DIR` (Docker/ECS secrets convention, e.g. `/run/secrets/anthropic_api_key`). Secrets are `SecretStr` and never logged. Each integration reports `configured: true/false` on the staff health page; when unconfigured it is disabled with a deterministic fallback (no AI explanations, no push, no CSAM provider ⇒ public images stay unpublished, etc.). Mobile builds receive only publishable values (`EXPO_PUBLIC_*`).

### D-092 — Lightweight specs per epic instead of the full interactive Spec Kit loop
Accepted · 2026-10-15 · Product owner · Process
Context: the full loop (specify → clarify → … → converge) pauses for human review at every step, about 8 stops per feature across ~40 features.
Decision: each epic gets `specs/NNN-<epic>/spec.md` (scope, FR/T IDs, acceptance, decisions used), written before code, plus tests mapped to T IDs. The interactive loop returns for new features after this build.

### D-093 — Guest mode keeps the device-only experience; accounts add sync, households and social
Accepted · 2026-10-15 · Architect · Mobile / App Store 5.1.1
Context: App Store guideline 5.1.1 says apps should not force sign-in for features that aren't account-based.
Decision: "Continue without an account" keeps the prototype's on-device pantry, preferences and suggestions. Signing in (Apple, Google, email code) unlocks households, sync, history, intake logging and community. On first sign-in the app offers a one-time import of guest data (E02-T07). Supersedes the "until E02" part of D-011.

### D-094 — Worker database role
Accepted · 2026-10-15 · Architect · Security
Decision: three roles. `cookcircle_owner` (migrations, owns tables); `cookcircle_app` (NOLOGIN group, no BYPASSRLS) granted to the `cookcircle_api` login; `cookcircle_worker` login with BYPASSRLS for cross-user jobs (account deletion, counters, notifications, exports, training snapshots). The worker never serves HTTP. Every worker handler is idempotent and audited when it touches personal data.

### D-095 — RLS context functions
Accepted · 2026-10-15 · Architect · Security
Decision: policies call `app.current_user_id()` and `app.current_household_id()` (read from transaction-local settings) and `app.is_household_member(uuid)` / `app.is_staff(text)`. The last two are `SECURITY DEFINER` with a pinned `search_path` to avoid recursive RLS. Staff writes to catalog tables are allowed by policy only when `app.is_staff('editor')` and the session is MFA-verified (`aal2` claim passed into `app.aal`).

### D-055 — Recommendation engine: multi-source candidates → feature ranking → diversity re-rank ("Netflix rows, Instagram signals")
Accepted · 2026-10-15 · Architect · AI · supersedes D-017, amends D-051 (personalization moves into the MVP; learning-to-rank stays evidence-gated)
Context: the owner wants dishes recommended the way Netflix and Instagram recommend content. Both use a funnel: many candidate sources, a ranker over rich features and engagement signals, then a re-ranker for diversity, freshness and integrity. Our constitution adds a hard safety layer in front.
Decision: five stages, all on the server.
1. **Eligibility (deterministic, D-050):** published and rights-cleared recipes (plus the household's own private recipes); diet pattern, exclusions and allergens; hidden and skipped-today recipes; equipment and time filters when set. Nothing downstream can add a recipe.
2. **Candidate sources** (each tags its candidates, like Netflix rows and Instagram sources):
   - `pantry`: quantity-aware coverage ("Cook with what you have").
   - `use_soon`: uses lots near their use-soon date.
   - `because_you_cooked`: item-to-item similarity to recent cooks and saves (ingredient-set Jaccard blended with co-cook counts from consenting households).
   - `taste`: cuisine, category and ingredient affinity from the household taste profile.
   - `trending`: decayed cooks and saves in the user's country over 7 days, from consenting households, shown only with ≥5 distinct households (k-anonymity).
   - `quick`: within the time available.
   - `fresh`: newly published.
   - `explore`: random eligible recipes with logged propensity.
3. **Ranking:** score = PRD §13 base (pantry 30, use-soon 20, macro fit 25, taste 15, time 10, disabled parts reweighted) + personalization terms (taste affinity, a Bayesian-smoothed cook-rate quality prior, context fit for meal type × time of day and weekday/weekend, a novelty bonus, a repetition penalty for recently shown or cooked). Every impression logs its feature vector so a learned model (Cycle 5, LightGBM LambdaRank, D-051) can replace the hand weights behind `ml.ranker.enabled` after shadow evaluation.
4. **Re-ranking:** maximal-marginal-relevance diversity over cuisine, main ingredient and cooking time; no repeats within a session; one exploration slot in five (with `personalization` consent) chosen by Thompson sampling over recipe Beta(cooks+1, impressions−cooks+1), propensity logged.
5. **Presentation:** a Today top-5 plus Netflix-style rows, each with a grounded reason ("Because you cooked Dal Tadka", "Uses your paneer before it goes off", "Popular in Canada this week", "Ready in 20 minutes").
Signals (Instagram-style implicit feedback, recency-decayed with a 21-day half-life): cooked +3, saved +2, opened detail +1, dwell on detail >20 s +0.5, skipped −0.3 (contextual, never permanent), hidden −3 (recipe excluded; its category dampened). Intake is never a signal (constitution II).
Consent: without `personalization` consent, the stages run with taste, history, because-you-cooked and exploration switched off. Collaborative aggregates use only consenting households.
Cold start: onboarding cuisines, diet and pantry seed the taste profile; popularity and diversity fill the rest.
Alternatives: an LLM-ranked feed (slow, costly, hard to evaluate, unsafe as a filter); pure collaborative filtering (fails with a small catalog and new users); a single pantry score (the old v0, not personal).
Revisit when: more than 50,000 consented impressions (train LambdaRank), or more than 2,000 recipes (add an embedding-based retrieval source with pgvector, D-052).

### D-056 — Community "For you" feed reuses the engine but stays off until the Cycle 3 gate
Accepted · 2026-10-15 · Architect · Social
Decision: the Following feed is chronological (D-062). A ranked "For you" tab (posts scored by predicted cook-from-post, save and reaction rates, with the same integrity and diet-safety filters) is built behind `social.for_you.enabled`, default off, as the PRD requires a chronological feed first.

### D-096 — Account deletion: 7-day cancellable grace, then purge
Accepted · 2026-10-15 · Architect · Privacy · App Store 5.1.1(v)
Decision: deletion starts in-app (or from the public web page) and is cancellable for `DELETION_GRACE_DAYS` (7). The worker then hands a shared household to the next member (oldest join), deletes a household of one with its kitchen data, purges the user's private rows (intake, targets, preferences, exclusions, saved, hides, feedback, sessions/impressions, devices), anonymises the profile and deletes the sign-in identity via the auth admin API when configured. Consent evidence and audit rows are retained as records of lawful processing (retention to be set with counsel, proposed 2 years).
Revisit when: counsel sets retention, or social content exists (gap 15 tombstones join this job).

### D-097 — Attestation verifiers are pluggable; `unverified` until implemented
Accepted · 2026-10-15 · Architect · Security · gap 4
Decision: the challenge/verify/record flow ships now (log-only, MVP). Apple App Attest and Play Integrity cryptographic verification plug in behind `Verifier`; until then every verdict is `unverified`, and `ATTESTATION_ENFORCE` stays false. Enforcement (E14-T02) requires both verifiers.

### D-098 — Analytics scope: authoritative server events; impressions stay in the database
Accepted · 2026-10-15 · Architect · Analytics · gap 1
Decision: server events come from the outbox through an allow-listed catalog (no nutrient, ingredient, diary or free-text fields; HMAC identity; per-event consent purpose). Per-card impressions are not sent to PostHog; they live in `recommendation_impressions` with features and propensities and are exported to the warehouse (E16) instead, which is cheaper and keeps exposure data under our control.

### D-099 — Learning-to-rank pipeline built early; models serve in shadow first
Accepted · 2026-10-15 · Architect · AI · amends D-051 timing (pipeline now, promotion still evidence-gated)
Decision: E16 is implemented locally: consent-filtered dataset builder with per-user lineage (T44, fails closed), LightGBM LambdaRank trainer with household split and NDCG@5 vs the logged baseline, a model registry (`candidate → shadow → promoted → retired`, audited), and a dependency-free tree scorer so the API serves models without LightGBM. Shadow mode logs `shadow_score` per impression without changing what users see; a promoted model reorders Today only when `ml.ranker.enabled` is on, never touches eligibility (D-050), and keeps the exploration slot. A synthetic simulator exercises the pipeline locally only. Promotion to real users still needs the Cycle 5 evidence gate: consented data volume, held-out lift and zero restriction violations.
---

## 12. Kitchen: pantry, cooking and intake (E04, E06)

### D-110 — Duplicate pantry taps return the existing lot; `new_lot` records a separate purchase
Accepted · 2026-10-15 · Architect · Domain
Decision: `POST /v1/pantry/items` with `new_lot: false` (the default) returns the household's oldest non-empty lot of that ingredient, preferring one in the same unit, and leaves it unchanged. If that lot's amount is unknown and the request has a quantity, the amount is filled in. A known amount is never overwritten by a tap. Lots that ran out (`empty`) do not absorb taps: a new lot is created. `new_lot: true` always creates a lot (two spinach purchases, FR-03). Concurrent adds of the same ingredient are serialized with `pg_advisory_xact_lock` keyed on household and ingredient, so the lots → household lock order (D-112) is preserved.
Alternatives: a unique index on (household, ingredient) (would forbid separate purchases); dedupe only by idempotency key (two taps send two keys).

### D-111 — Cook plan across several lots
Accepted · 2026-10-15 · Architect · Domain · extends D-016
Decision: recipe lines for the same ingredient are summed when they share a unit. With mixed units the ingredient is `verify_remaining`. Known stock in the recipe's unit that covers the amount is `deducted`, drawn oldest label date first, then purchase date, then creation. When known same-unit stock is short but other lots have an unknown amount or a different unit, the line is `verify_remaining` and nothing is deducted. Lots that ran out count as known 0, so a cook racing an earlier cook of the last 200 g gets `insufficient` (409), not a silent `not_in_pantry`. With `accept_shortfall`, every short same-unit lot is set to 0. `used` may only name recipe ingredients; substitutions come later.
Consequences: users with an old empty lot see a reviewable shortfall until they remove it or add stock.

### D-112 — Kitchen lock order, membership re-check and idempotency semantics
Accepted · 2026-10-15 · Architect · Domain · constitution V
Decision: every stock mutation takes locks in one order: the caller's `household_members` row `FOR SHARE` (blocks a concurrent removal, T13) → pantry lots `FOR UPDATE` by id → the household row (revision bump). Intake takes membership → cook row. Any active member may add, edit, remove, cook and undo household stock. Idempotency (`common/idempotent.py`): a concurrent request with the same key waits for the first and replays its stored response. Any error rolls back the whole transaction, including the key claim, so a 409 is not replayed and the user can retry with `accept_shortfall`. `cook_events.operation_key` = `user_id:key`, so `cook_retry_guard` is a second line of defence.

### D-113 — Undo reports dependent intake as a count only (migration 0005)
Accepted · 2026-10-15 · Architect · Privacy
Context: §11 says undoing a cook with dependent intake must show the discrepancy, but RLS hides other members' diaries (constitution II).
Decision: `app.cook_dependent_intake_count(uuid)`, a SECURITY DEFINER function, returns only the number of active entries on a batch in a household the caller belongs to. Undo returns it as `dependent_intake_entries` and never edits any diary. Logging a portion of an undone cook returns 409 `cook_undone`. Disclosure is no more than `portions_remaining` already reveals.

### D-114 — Removing a lot is a hard delete; history survives in movements
Accepted · 2026-10-15 · Architect · Domain
Decision: `DELETE /v1/pantry/lots/{id}` writes a `remove` movement, then deletes the row. Movements and cook usage keep ingredient, unit and amounts, and their lot reference becomes NULL (FK `SET NULL`). Undo of a cook whose lot was removed re-creates a lot with the restored amount.

### D-115 — Intake snapshots for portions and manual food
Accepted · 2026-10-15 · Architect · Nutrition
Decision: a `cook_portion` entry's snapshot is the cook's per-serving snapshot (Part 1d format) with every nutrient value multiplied by the portions as exact Decimal strings, `basis: "logged_portion"`. Null stays null, and the sources and assumptions are carried over. A manual entry stores what the user typed, `basis: "manual_entry"`; anything not typed is null. `portions_remaining` is decremented under a lock on the cook row. Logging more than remains returns 409 `portion_exceeds_batch`. Deleting or reducing an entry returns portions to the batch, capped at `servings_made`.

### D-116 — Day totals: logged food only, partial data explicit
Accepted · 2026-10-15 · Architect · Nutrition · T49
Decision: `GET /v1/me/intake/summary` sums active entries for the local date. For each of energy, protein, carbohydrate and fat it returns `total` (sum of known values), `known_entries` and `incomplete_entries`. `total` is null, not 0, when entries exist but none has that nutrient. The response is labelled `basis: "logged_food"`. `local_date` is fixed at write time from the profile's time zone, and an explicit override is allowed (§16).

### D-117 — "Use soon" hint thresholds
Accepted · 2026-10-15 · Product · Domain
Decision: `use_soon_hint` is true when the label date (any type) is within 3 days, or when `created_at + ingredient.use_soon_days` falls within 2 days, in the household's time zone. It is false for empty lots. It is named a hint because it is a priority heuristic, not a safety judgement (FR-03).
Revisit when: E05 needs a graded use-soon score.

### D-118 — Catalog-food intake waits for the nutrition engine
Accepted · 2026-10-15 · Architect · Nutrition
Decision: `kind: "catalog_food"` is in the contract but returns 501 `not_yet_available`. A TODO hook in `intake/routes.py` will call the nutrition module's service interface (another branch) for a versioned snapshot. No nutrient maths for catalog foods is duplicated here.

### D-119 — Privacy-review hardening of kitchen idempotency and attribution
Accepted · 2026-10-15 · Architect · Privacy
Context: privacy review of the E04/E06 diff (no blockers).
Decision:
- Household-scoped idempotency scopes include the household id (`pantry.add:<hid>`, `cook.confirm:<hid>`, `cook.undo:<hid>`). A user who switches households never gets a stale replay from the old one.
- `intake.log` stores only `{id}` in `idempotency_keys`. A replay re-reads the entry under RLS, so diary content is never duplicated there.
- `impression_id` on a cook must be one of the caller's own impressions (RLS own-only), otherwise 422 `unknown_impression`.
- Intake edits and deletes that touch the shared batch re-check membership with the T13 lock first.
- Changing portions on an undone cook is 409 `cook_undone`.
Open (not in this change): a purge job for expired `idempotency_keys`, honouring `expires_at` on replay, and adding the table to the account-deletion ledger (common/ops.py is shared). Tighten the `intake_revisions` WITH CHECK in 0002 to require entry ownership in a later migration.
---

## 13. Catalog and nutrition (E03, 2026-10-15)

### D-100 — The dev seed publishes draft recipes locally, labelled "draft, not yet reviewed"
Accepted · 2026-10-15 · Architect · Content
Context: the 19 starter recipes (D-013) have not been reviewed yet, but the app and the recommender need published catalog rows to work locally.
Decision: `cli seed` upserts by slug and sets recipes to `status = 'published'`, `trust_tier = 3`, while their versions stay `review_state = 'draft'`. The API returns `review_label: "draft, not yet reviewed"`. The seed refuses to run when `ENVIRONMENT` is staging or production. `--dev-approve-mappings` works only in local/test and marks proposals reviewed with the note "dev-seed". The seed may recompute snapshots only for seeded draft versions that never went through the publish gate (`published_at` is null). Cooks and intake keep their own snapshot copies.
Alternatives: seeding as `draft` (the app would have nothing to show locally); seeding as reviewed (that would claim a review that never happened).
Consequences: production content is published only through the staff publish gate (D-106).
Revisit when: E03-C1 delivers reviewed recipes.

### D-101 — Starter ingredients are seeded `reviewed`; mappings and recipe versions are not
Accepted · 2026-10-15 · Lead + Architect · Content
Context: RLS shows only `reviewed` ingredients to non-staff users. The recommender treats an invisible ingredient as unknown and blocks the recipe (T31).
Decision: the seed sets `ingredients.review_status = 'reviewed'`, because their identity, aliases and allergens are set editorially (D-013, D-014). Nutrition mappings stay `proposed` until approved, and recipe versions stay `draft`. A recipe is recommendable only when `trust_tier = 3` and `status = 'published'`.
Consequences: the publish gate also requires every ingredient in a version to be reviewed.

### D-102 — CNF import runs as an owner-role CLI with raw staging and a code map
Accepted · 2026-10-15 · Architect · Nutrition
Decision:
- `download-cnf` fetches Health Canada's CNF 2015 CSV zip (canada.ca `.../fiche-nutri-data/cnf-fcen-csv.zip`) to `services/api/var/data/` (git-ignored) and prints its SHA-256 (fb77503d…4b0367 on 2026-10-15).
- `import-cnf` stages every CSV row unchanged in `staging.cnf_rows`. That schema is owner-only, with RLS on and no grants.
- It maps NutrientIDs through `app.nutrient_code_map` (208, 203, 205, 204, 291, 269, 606, 307), then upserts `food_sources` (`CNF`, `CNF-2015`, `crown-open`, EN+FR) and `food_nutrients`, writing only rows that differ. Re-running a release changes 0 rows (T46).
- NutrientSourceID 12 (assumed zero) is stored as 0 with `value_basis = 'assumed_zero'`. Blank or absent values stay absent (T47). Calculated sources are flagged as `calculated`.
- Food state is `raw` unless the description names a cooking method.
- Conversion-factor and refuse files are staged but seed nothing yet: CNF measures are per food and need editorial mapping first.
- Each run is logged in `app.food_import_runs`.
Alternatives: a worker job now (deferred: the CLI is the same code and a worker wrapper is trivial); importing through the API role (it would need write grants on reference data).
Revisit when: FDC is added or Health Canada publishes a new CNF release.

### D-103 — A recipe nutrient is unknown if any required ingredient lacks it
Accepted · 2026-10-15 · Architect · Nutrition
Decision: the nutrition engine (`nutrition/engine.py`, Decimal only) sets a recipe nutrient to `null` when any non-optional ingredient lacks a reviewed mapping, lacks a verified unit conversion, or lacks that nutrient. Summing the rest would understate. Statuses:
- `complete`: all four core macros are known.
- `partial`: at least one ingredient has data.
- `unknown`: no ingredient has data.
The snapshot keeps the Part 1d shape exactly. Ingredient gaps are written as plain sentences in `assumptions`. Gram amounts count as edible portion. Optional ingredients are excluded, and the snapshot says so.
Consequences: recipes with garam masala, paneer, curry leaves or vegetable stock (no CNF generic food) stay partial until an editor maps an FDC food (D-108).

### D-104 — Snapshots freeze at first publication; the transport form is a 2-dp decimal string
Accepted · 2026-10-15 · Architect · Nutrition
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

## 14. Media pipeline and household subscriptions (E14-T01, E17-T01)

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

## 15. Cycle 2: planning, shopping, leftovers, receipts and barcodes (C2-A…C2-D)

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

## 16. Mobile app on the real API (Cycle 1, 2026-10-15)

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
## 17. Community build (E12–E15, Cycle 3 behind switches, 2026-10-15)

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

## 18. Mobile app, Cycle 2 screens and remaining Cycle 1 gaps (2026-10-15)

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

---

## 19. Chat (Cycle 4)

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

---

## 20. Mobile community (Cycle 3)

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

## 21. Chat privacy-review hardening (E18, 2026-10-16)

### D-210 — Chat photos need `purpose = 'chat'` and a real scan verdict
Accepted · 2026-10-16 · Trust & safety · Chat / Media · D-064, D-199
Decision:
- The media pipeline records `variants.scan = {csam_checked, classifier}` on every processed asset.
- A chat attachment must be the sender's own `purpose = 'chat'` asset, `private` and `clean`, with `csam_checked = true` and `classifier = 'pass'`. Both the API and `app.chat_attachment` enforce this.
- An image is refused when it is "clean" only because no CSAM provider is configured, when the classifier sent it to review, or when it is a receipt or other purpose.
Consequences: chat photos stay unavailable until a CSAM provider is configured (D-091), which is intended.

### D-211 — Push previews re-check access at send time
Accepted · 2026-10-16 · Privacy · Notifications · D-195
Decision: the worker bypasses RLS, so before adding a preview it re-checks that the recipient is still an active member, the conversation hasn't ended, the message isn't hidden or deleted, and no block exists between sender and recipient. If any check fails, the push names the sender only.

### D-212 — Chat attachments are purged with their message; CSAM evidence never
Accepted · 2026-10-16 · Privacy · Chat / Media · D-196
Decision:
- When the sender deletes, staff remove, retention expires, or the account is deleted, the chat photo's row is deleted. Its stored objects go through `media.purge_objects`, but only if no live message still uses the photo.
- `blocked` assets are excluded, because they are CSAM evidence and stay in the restricted store.
- Case-evidence retention for chat snapshots is proposed at 24 months after the case closes, and is flagged for counsel (`specs/018-chat`).

### D-213 — Blocks inside groups
Accepted · 2026-10-16 · Trust & safety · Chat · D-071, D-192
Decision:
- A group can't be created while any pair of its members has a block.
- A block made later doesn't end the group. Member reads hide each side's messages from the other (RLS), and notifications and previews between them are suppressed.
- Either person can leave.
Revisit when: research shows people expect a block to remove the other person from shared groups.

### D-214 — Urgent chat reports hide; only a human decision clears content
Accepted · 2026-10-16 · Trust & safety · Chat · D-168, D-193, D-132
Decision:
- `csam` and `self_harm` reports set `messages.hidden_at`, which hides the message from all members, and broadcast `message.deleted`. Text and attachment stay in place for review.
- The case snapshot records `media_asset_id`.
- For CSAM, the worker copies the stored variant and a manifest into the restricted bucket, blocks the asset and records the mandatory-report obligation.
- Staff `remove` clears content; `restore` unhides.
- Staff act only through `app.moderate_chat_message`.

### D-215 — Chat idempotency stores ids only
Accepted · 2026-10-16 · Privacy · Chat · D-194
Decision: `createConversation` and `sendMessage` store `{"id": …}` in `idempotency_keys` and rebuild the response under the caller's RLS when replayed. Names, previews and message text are never persisted there.

### D-216 — Edits obey `can_send`; ended DMs get no read receipts
Accepted · 2026-10-16 · Architect · Chat
Decision:
- Editing requires `app.can_send(conversation_id)` in the API and in the `messages_update` policy. Deleting (tombstoning) stays allowed so people can still remove their own words.
- Read-receipt broadcasts are skipped when a DM has ended.

### D-217 — Protected chat columns via API-role guard triggers and definer paths
Accepted · 2026-10-16 · Architect · Security · D-095
Decision:
- Invoker guard triggers run only when the statement's role is the API login, detected through `pg_auth_members` so a superuser owner is never mistaken for it.
- Under them, members may change only their own `muted` and `last_read_message_id`, and may set `left_at` once (never back to null; never `role`).
- Conversations may change only `title` (groups) and `last_message_at`.
- `ended_at` moves only through `app.end_direct_conversation` (block) and `app.reopen_direct_conversation` (eligible again).
- SECURITY DEFINER functions and the worker are exempt by construction.

### D-218 — Staff see chat only through snapshots; scale counts admin or worker only; removals broadcast
Accepted · 2026-10-16 · Trust & safety · Chat · D-193, D-198
Decision:
- Moderation `TARGET_SQL` no longer reads `messages`, so the case snapshot is the only staff view.
- Staff hide, restore and remove broadcast `message.deleted` (or `message.created` on restore) so clients refresh.
- `app.chat_scale_counts()` admits only an MFA admin or a worker login (checked on `session_user`).

### D-219 — Member inserts enforce conversation shape
Accepted · 2026-10-16 · Architect · Chat · D-071
Decision: the `members_insert_chat` policy, through `app.chat_insert_allowed`, enforces three rules. A DM has exactly two members. Group members must be mutual follows with active accounts (`app.is_mutual_follow` now checks both profiles are active), and a group holds at most 10 active members. The person adding must still be an active member.
---

## 22. Trust & safety console (Cycle 3)

### D-220 — Child-safety cases are restricted evidence everywhere in staff tooling
Accepted · 2026-10-16 · Architect · Trust & safety · FR-13, gap 12, D-064, D-132
Decision:
- A moderation case is `restricted` when any signal on it is child safety: `source = 'csam'`, `reason = 'csam'`, or any report or chat report on the case with reason `csam`. A later CSAM report merged into a case opened for another reason counts too (`open_moderation_case` keeps the first source and reason).
- For restricted cases, `GET /v1/admin/moderation/cases/{id}` does not read the target. It returns empty `evidence`, a null `target_preview` and null report `details`. Reasons, dates, decisions and the audit trail are still returned. The view audit row records `restricted: true`.
- On a restricted case the actions endpoint refuses `restore` and `dismiss` (409 `restricted_case`), because nobody can see the evidence and so nobody may make the content visible again from the console. `hide`, `remove`, `warn` and `suspend_posting` still work.
- `suspend_posting` now requires `suspend_days` from 1 to 365 (422 otherwise). A permanent suspension stays reserved for the repeat-infringer rule.
- The admin console shows only that the evidence is restricted, plus the escalation path (the trust & safety lead on call and `docs/runbooks/csam-response.md`). Staff can record a decision with a note, and the note guidance says never to describe the content. No media is ever rendered, for any case.
- The case audit trail includes rows matched by `delta.case_id` only when they were written by staff roles, so a member-side row can never expose its actor.
Revisit when: counsel signs off the CSAM runbook and names who may access restricted evidence.

### D-221 — The moderation console shows the case snapshot, never live content
Accepted · 2026-10-16 · Architect · Trust & safety · FR-13, §13, D-168
Decision:
- Case pages render only `evidence`, the snapshot copied when the case opened (post or comment text, chat context, watch-list terms, near-duplicate match, claimed work). The API's live `target_preview` stays on the server and is never rendered or sent to the browser. Chat attachments appear only as "Attachment (not shown)".
- Watch-list cases store no text snapshot, so the console shows only the matched terms. Adding a snapshot to those signals is a later API change.
- The queue gains a `target_type` filter. Case reports now include chat reports (`message_reports`). `GET /v1/admin/moderation/cases/{id}/audit` (trust_safety or admin, aal2, audited) returns `action`, `actor_id`, `role` and `created_at` for that case's audit rows, newest first, capped at 200. It returns no deltas, so notes and terms are not exposed a second time.
- The console requires a note (3–1000 characters) for every decision even though the API makes it optional. Each decision needs a confirmation step and sends a per-submission Idempotency-Key.
- Navigation shows Moderation to `trust_safety` and `admin`. Pages also check the role, and the API remains the authority.

### D-222 — No "escalate" action until the owner defines one
Proposed · 2026-10-16 · Product · Trust & safety · FR-13, C2-J
Context: the console brief asked for an escalate action. The moderation API has none (`hide`, `restore`, `remove`, `warn`, `suspend_posting`, `dismiss`), and neither the PRD nor spec 014 defines what escalation changes. Candidates are an assignee (`moderation_cases.assigned_to` exists but is unused), a priority bump, or paging.
Decision: the console offers only the API's actions. Urgent and restricted cases show a written escalation path to the on-call trust & safety lead instead of a button.
**Action for the accountable owner:** define escalation (who, what state change, SLA, notification) so it can be specified and built.

## 23. Mobile chat (Cycle 4)

### D-230 — Chat UI is switch-gated; chat photos need a published availability signal
Accepted · 2026-10-16 · Architect · Mobile / Chat · D-090, D-200, D-210
Decision:
- Every chat surface (You → Messages, the Community header button, "Message" on a mutual follow's profile, and the `/chat` screens) appears only when `/v1/config` has `chat.enabled` on and the account is adult-attested. If config can't be loaded, chat stays off. Guest mode never shows chat.
- The API doesn't yet say whether chat photos can be sent; they need a configured CSAM provider (D-210). The app reads `chat.attachments.enabled` (which also needs `chat.enabled`). The server doesn't define it, so it is always off: the photo button explains "Photos aren't available yet", and nothing is uploaded. If a send still returns `invalid_media`, the app shows the same message.
- Once that switch is on, photos go through the existing media pipeline with `purpose = 'chat'`. The upload counts as done at `clean` (private photos are never `published`).
- Received photos are fetched only from the member-only attachment endpoint, with the bearer token and a memory-only image cache (D-199).
**Action for the API owner:** add `chat.attachments.enabled` to the switch defaults (default off), and turn it on only where a CSAM provider is configured; or publish an equivalent field.

### D-231 — Chat delivery on mobile: polling while focused, not Realtime yet
Accepted · 2026-10-16 · Architect · Mobile / Chat · D-070, D-190, D-191
Decision: an open thread refetches messages every 5 s, and the inbox and thread header every 15 s, but only while the screen is focused. Everything refetches when the app returns to the foreground. Read markers are sent for the newest message, once per change, only while the thread is in front.
Reason: the Realtime policy is unverified on a live Supabase project (spec 018 known gaps), and broadcasts are only hints that trigger an API fetch (D-191). Polling gives the same result through the same API under RLS.
Revisit when: the `chat:<id>` Realtime policy is verified on staging. Then subscribe as the spec's client contract describes, and keep polling as the fallback after reconnects.

### D-232 — No message text leaves the screen on the device
Accepted · 2026-10-16 · Privacy · Mobile / Chat · D-191, D-195, constitution XI
Decision:
- Chat code doesn't log, has no analytics events and builds no local notifications. A test checks that no chat module calls `console`, Sentry or `track(`.
- Message pages sit in the in-memory query cache under the account key, kept for 5 minutes after leaving a thread, and purged on sign-out. Sign-out also clears expo-image's memory cache, which holds chat photos keyed by URL. Nothing is written to disk.
- Error messages come from client-side strings keyed by the API's error code. Server text is never echoed.

### D-233 — Safety in chat: a menu on every message, block and mute per person
Accepted · 2026-10-16 · Trust & safety · Mobile / Chat · D-071, D-193, D-202, Apple 1.2
Decision:
- Every message from someone else has the shared ⋯ menu (`SafetyMenu`, target `message`).
  - **Report** uses the shared reason sheet and the chat report endpoint, so the case gets its snapshot. The Idempotency-Key is held per report attempt.
  - **Mute** and **Block** act on the sender's handle. Blocking first asks for confirmation and states that the DM ends for both people. After a block, the chat cache refreshes.
- Your own messages offer **Edit** (within 15 minutes, only while you can send) and **Delete** (with confirmation). They never offer Report.
- Chat details lists each person with Mute, Block and View profile. It also has Mute this chat and Leave group (groups only). DMs explain that blocking is how to end them.
- Deleted messages, and messages without content, render as one neutral, localized placeholder ("Message no longer available"). Hidden messages aren't returned by the API at all (D-213, D-214).
- Every action is a labelled button; there are no swipe or long-press-only gestures.
Gap: blocking and muting a person work by handle only (`/v1/blocks/{handle}`, `/v1/mutes/{handle}`). A household member without a public profile can't be blocked or muted from chat, so the app says so and offers muting the chat, reporting messages and contacting us instead (leaving the household is the remaining remedy). **Action for the API owner:** consider a block-by-user-id path for chat.

### D-234 — Starting chats: household list plus exact-handle lookup confirmed as mutual
Accepted · 2026-10-16 · Product · Mobile / Chat · D-071, D-192
Decision:
- New DM: household members are listed directly, since no profile is needed (D-192). Other people are found by typing their exact @handle. `getProfile` must then confirm a mutual follow before "Message" or "Add" appears. Otherwise the app explains that you need to follow each other.
- New group: the same lookup, up to 9 others (10 with you), and an optional title of at most 60 characters.
- A photo whose send failed keeps its uploaded media id, so "Try sending the photo again" reuses the same Idempotency-Key and never posts it twice.
- Create uses a screen-held Idempotency-Key per body, so a retry opens the same conversation instead of creating a second one.
- A profile shows "Message" only for mutual follows.
Gap: the API has no "my mutual follows" list, so the people picker can't browse. **Action for the API owner:** a paged `GET /v1/me/mutual-follows` (or a filter on follows) would let the picker list people instead of requiring an exact handle.

### D-240 — Server switch for chat photos
Accepted · 2026-10-16 · Architect · Chat · D-210, D-230
Decision: `chat.attachments.enabled` is a server kill switch, off by default and published in `/v1/config`. While it is off, a send carrying `media_id` returns 404 `feature_disabled`. Text messages are not affected. Turning it on is not enough by itself: D-210 still refuses any photo without a real CSAM scan verdict. The mobile app already reads this switch (D-230).

### D-241 — A daily meal pick and follower-only food updates

Accepted · 2026-12-13 · Product and architecture · D-090, D-200, D-205

Today highlights the first eligible result. The Swap action rotates through the same ranked results and never writes skip feedback or records intake. Filters, other candidates and recipe actions remain available. The private diary surfaces logged energy and offers a separate share composer without sending any entry, identifier or nutrition total to it.

An explicit food update stores the user’s caption and approved optional media only. It has its own persistent marker and is follower-only. The API and database reject a household, recipe or nutrition projection for this new post type. Existing cook posts retain their audience, optional recipe estimates and tagging rules. Community remains gated by the existing pilot and moderation controls. [Specification](../specs/019-daily-pick-food-updates/spec.md)

## 24. Social circle (PRD Part 2, Cycle 3)

### D-242 — One Share button; audience picker with Friends as default
Accepted · 2026-12-21 · Product owner · Social · FR-14
Context: the owner wants Instagram-style sharing that is easy enough for older and younger users alike, with app suggestions but full user control.
Decision: a single Share entry offers Snap what I made, What I'm cooking, Plan a gathering and Import a reel. Every post has an audience picker: Circle, Friends (approved followers) or Public. Friends is pre-selected and Public never is. "What I'm cooking" may be suggested from the meal plan or today's pick, but nothing is visible until the author edits and confirms it. A plan post never implies cooking or eating (constitution I).
Alternatives: auto-sharing the week plan (rejected: silent disclosure of household data); manual-only posting (rejected: loses the low-effort Strava-style habit).
Consequences: `public_activities` gains a circle audience and a post kind; T53–T55.
Revisit when: pilot data shows the Friends default suppresses sharing below target.

### D-243 — Private, invite-only circles
Accepted · 2026-12-21 · Product owner · Social · FR-15
Decision: circles are invite-only groups (owner, admin, member; cap 150 as a proposal) with their own feed and gatherings. Invites come from Friends or a single-use, expiring link. There is no public circle directory in this cycle.
Alternatives: public clubs (deferred: needs per-club moderation); one feed only (rejected: potluck and lunch groups need a shared space).
Revisit when: moderation capacity allows public clubs.

### D-244 — Gatherings protect the host's address
Accepted · 2026-12-21 · Product owner · Social · FR-16, D-210
Decision: gatherings have date, time, place, RSVP with waitlist, who-brings-what slots and an event thread reused from E18 chat. Guests can be invited from Friends, a circle or a private link, and must sign up to RSVP. The exact address goes only to accepted guests and is purged 7 days after the event. Guest dietary notes are opt-in per gathering, visible to the host only, and never read from private targets (constitution II).
Revisit when: hosts ask for recurring gatherings.

### D-245 — Home pop-ups: free first, public listing only for verified hosts
Accepted · 2026-12-21 · Product owner · Social / Legal · FR-17
Context: the owner wants home cooks to run small pop-up restaurants, nooks and speakeasy-style supper clubs from home, with a public "near me" list.
Decision: no money moves in the app in this cycle; a suggested contribution can be shown as text. Public listing requires staff verification, an attestation that the host follows local food and home-business rules, and an allergen note. Location is neighbourhood-level only. Guests request seats, and the host approves them before the address is released. Reports can pause a listing.
Consequences: **new data use (coarse location) and legal exposure: counsel must review home-food rules and liability before `social.popups.enabled` is turned on.** Flagged to the accountable owner per AGENTS.md.
Alternatives: in-app paid tickets (deferred: needs a payments partner, refunds and permits); invite-only only (rejected by the owner: discovery is the growth loop).
Revisit when: counsel sign-off is in hand and paid ticketing is requested.

### D-246 — Reel-style discovery feed: photos and recipes first, no video upload
Accepted · 2026-12-21 · Product owner · Social / Recommendations · FR-18, D-051, D-081
Decision: a full-screen vertical swipe feed with Next and Previous buttons. Eligibility (exclusions, allergies, blocks) is computed in code first. The ranking then reuses the deterministic pipeline signals: taste, pantry match and social closeness. Affiliate signals and calorie sorting are excluded. User video upload waits for a video moderation pipeline.
Revisit when: image moderation cost and load are known (gap 12).

### D-247 — Instagram reel import: link plus the user's own text only
Accepted · 2026-12-21 · Product owner · Content rights · FR-19, constitution X
Decision: store only the reel URL and the text the user types or pastes. Never download, rehost or scrape the video. Ingredients go through the UGC parser. The result is a private recipe card credited to the original creator. Sharing posts the link and the user's own notes. Creator name, title and thumbnail come from Meta's oEmbed only with an approved app token, are shown under Meta's display terms, and the feature works without them.
Consequences: Meta platform terms review before `social.reel_import.enabled` is turned on.
Revisit when: Meta offers a content-licensing route or creators opt in to CookCircle directly.

### D-248 — "Friends" means approved followers
Accepted · 2026-12-21 · Engineering · Social · FR-14, spec 020 R1
Decision: the existing `followers` visibility is the "Friends" audience, and invites "from Friends" go to people who follow the inviter (approved follow rows). No separate friends graph.
Alternatives: mutual follows only (too narrow for people who rarely follow back); a friends table (duplicates follows and their block handling).
Revisit when: users ask to invite people they follow but who don't follow them.

### D-249 — Post kinds, circle audience and dish rows
Accepted · 2026-12-21 · Engineering · Social · FR-14, spec 020 R2
Decision: `public_activities.kind` (`cook`, `food_update`, `photo`, `cooking_tonight`, `cooking_week`) is backfilled from `is_food_update`; `visibility` adds `circle` with `circle_id`. Cooking-card dishes live in `activity_dishes` rows, not JSON. A photo post needs a published photo; cooking cards need 1–12 dishes and never carry a cook, household or macros; food updates stay followers-only (D-241). Kind and circle can't change after posting (trigger).
Revisit when: a new share kind is added.

### D-250 — Cooking cards expire in the read policy
Accepted · 2026-12-21 · Engineering · Social · FR-003a, spec 020 R3
Decision: cooking cards get `expires_at` (24 h tonight, 7 d week) unless "Keep on my profile" is chosen. The RLS read policy hides expired cards from everyone but the author, so feeds, profiles, comments and reactions all follow one rule; no cleanup job is needed for correctness.
Revisit when: authors want to edit an expiry after posting.

### D-251 — Circle posts appear only in the circle's feed
Accepted · 2026-12-21 · Engineering · Social · FR-15, spec 020 R4
Decision: the following feed and profile posts exclude `visibility = 'circle'`; circle posts are read through `GET /v1/circles/{id}/feed`, and RLS still requires current membership for any direct read (T56).
Revisit when: users ask for a combined home feed.

### D-252 — Single-use, hashed invite links for circles and gatherings
Accepted · 2026-12-21 · Engineering · Social / Security · FR-15, FR-16, spec 020 R5
Decision: one `social_invites` table; a 32-byte token is returned once and stored only as `crypto.digest(token, "social_invite")`, single use, 7-day expiry, revocable, rate-limited (`social.invite` 30/h, `social.redeem` 20/h). Redemption runs in a security-definer function and refuses blocked users with a neutral message. Mobile opens `/join/<token>` and acts only when the person taps Join.
Revisit when: hosts ask for multi-use links.

### D-253 — Guest acceptance and waitlist rules live in the database
Accepted · 2026-12-21 · Engineering · Social · FR-014, FR-014a, spec 020 R6, constitution V
Decision: RSVP, approve, remove, claim and cancel are security-definer functions that lock the gathering row `FOR UPDATE` first. Direct and circle guests are accepted while places remain, otherwise waitlisted; link guests are pending until the host approves. Freed places promote the oldest waitlisted guest and emit `social.gathering_promoted` in the same transaction. RSVP is a `PUT` that sets the caller's reply, so a retry yields the same state; it does not take an `Idempotency-Key` (deviation from tasks T021, which said idempotency on RSVP). Create, invite, link, claim and cancel do.
Revisit when: RSVP gains side effects that a retry could duplicate.

### D-254 — Address and dietary notes in their own tables, purged after the event
Accepted · 2026-12-21 · Engineering · Social / Privacy · FR-016, T58, T59, spec 020 R7
Decision: the exact address is in `gathering_addresses` (read: host or accepted guest) and dietary notes in `gathering_dietary_notes` (read: author or host), because RLS can't hide a single column. An hourly job deletes both 7 days after `ends_at`, or after `starts_at` + 6 h when there is no end; cancelling deletes them at once. The neighbourhood field refuses text that looks like a street address. Neither is sent in notifications or logs.
Revisit when: hosts need the address kept for recurring gatherings.

### D-255 — Gathering chat membership is synced inside the gathering functions
Accepted · 2026-12-21 · Engineering · Social / Chat · FR-016, spec 020 R8
Decision: conversation kind `gathering`, one per gathering, created when the first guest is accepted while chat is on. Members are always the host plus accepted guests; `gathering_chat_sync` runs inside RSVP, approve, remove and promotion, so promoted waitlist guests join without an API round trip. This replaces the planned `chat/service.py` helpers (deviation from T022). Blocked senders stay hidden by the existing 0015 message policy.
Revisit when: chat moves to its own service.

### D-256 — Circle and gathering notifications
Accepted · 2026-12-21 · Engineering · Social / Notifications · spec 020 R9
Decision: notification kinds `circle` and `gathering`, written by the worker from outbox topics `social.circle_invited` and `social.gathering_invited/changed/promoted/request/cancelled`, under the existing 5-per-day push cap and per-kind preferences. Text is neutral and never includes the address, notes or food.
Revisit when: hosts ask for reminders before an event.

### D-257 — Big steppers for date and time
Accepted · 2026-12-21 · Engineering · Mobile / Accessibility · spec 020 R10
Decision: gatherings use two large −/+ rows (day with Today/Tomorrow labels, time in 15-minute steps) built on the adjustable accessibility role, instead of a native date-picker dependency.
Revisit when: usability tests (E19-T08) show people want a calendar.

### D-258 — Circles and gatherings ship dark
Accepted · 2026-12-21 · Engineering · Release · spec 020 R11
Decision: `social.circles.enabled` and `social.gatherings.enabled` default off and require `social.enabled`; new post kinds use `social.posting.enabled`, and circle-audience posts also need the circles switch. The server answers `feature_disabled`, and the app hides entries when off.
Revisit when: the pilot is approved.

### D-259 — Release 1 defaults for the security checklist gaps
Accepted · 2026-12-21 · Engineering · Social / Privacy · spec 020 checklists/security.md
Decision: the host sees all guests; accepted guests see accepted guests; others see counts only (CHK004). Food updates stay followers-only; photos and cooking cards may be public (CHK012). Past circle posts stay in the circle when the author leaves (CHK014). Deleting a circle removes circle-based visibility but keeps existing guest rows (CHK015). Cancelling deletes address and notes at once and notifies guests (CHK017). Account deletion cascades guest rows, notes and claims (CHK018). Addresses, notes and tokens are never logged or sent to analytics (CHK022). Circle and gathering writes use the posting attestation dependency (CHK023).
Revisit when: the reviewer marks any checklist item as not met.

### D-269 — Privacy-review hardening for Social Circle
Accepted · 2026-12-22 · Engineering · Social / Privacy · spec 020 T032
Context: the privacy reviewer found three places where database policy was wider than intended (B1–B3), plus nine smaller items.
Decision: migration 0018 lets an invite's creator only revoke it and freezes its target, token and expiry (B1); redeeming re-checks that the link's creator still owns or administers the circle (or still hosts the gathering) and refuses anyone the circle owner has blocked, and direct circle invites apply the same owner-block check (B2); a trigger stops hosts directly changing a gathering's chat, status, purge time or host (B3). Guards tell direct statements from definer functions by `current_user` versus `session_user`. Also fixed: no tags on circle posts (N2), food updates cannot be circle posts in the database (N3), the pending count is returned only to the host (N6), "For you" filters expired cards in the query (N7).
Deferred with owner review: N1 (leaving a circle keeps gathering rows gained through it; revisit with E19 release 2), N4 (invite token in the web URL path; move after `#` when the web join page ships), N5 (member and guest user ids visible to fellow members), N8 (idempotency hash covers the address), N9 (gathering chat history kept after cancel).
Consequences: tests in test_social_hardening.py; they fail without 0018.
