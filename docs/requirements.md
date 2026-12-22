# CookCircle — Product Requirements and Engineering Architecture

**Working name:** CookCircle; brand and trademark availability have not been checked.  
**Version:** 0.1, 6 October 2026.  
**Status:** Proposed engineering baseline. Confirmed decisions are distinguished from assumptions. This is a build specification, not an implemented application or a tested performance report.  
**Audience:** Product owner, 2–4 developers, designer, QA, nutrition/content reviewer, and AI coding agents.

## 1. Executive decision

Build native iPhone and Android applications using Expo/React Native and TypeScript, backed by a Python/FastAPI modular monolith and managed PostgreSQL. The first release helps a household choose an achievable meal from its kitchen inventory and helps each adult record the portion they actually ate against their own calorie and macro goals.

The defining loop is **add ingredients → choose a meal → confirm cooking → log a personal portion → refresh inventory → improve the next suggestion**. A receipt is evidence of a purchase; cooking consumes ingredients; eating creates a personal nutrition record. These are separate events.

Launch with a reviewed, rights-cleared recipe catalog, deterministic dietary filtering, transparent nutrition estimates, and an optional bounded AI ranking/explanation layer. Add receipt import and weekly planning after the core loop is validated. Build the “Strava for cooks” community around completed cooking activities in later cycles. Do not make public feeds, chat, shopping integrations, or model training prerequisites for the first useful release.

### Confirmed decisions

| Decision | Confirmed requirement |
| --- | --- |
| Platforms | iPhone and Android apps from launch |
| First audience | Households tracking calories/macros and reducing grocery waste/cost |
| Team | 2–4 developers |
| Product direction | Pantry-based recommendations first; cooking community, chat and shopping later |
| Interaction | Image-based ingredient selection and an optional swipe-based recipe chooser |
| Long-term AI | Evaluate frontier, Jev and Qwen options; collect appropriate data for proprietary algorithms later |

### Assumptions and unresolved decisions

Every item below is an **ARCHITECT ASSUMPTION**, not a user-confirmed requirement. The implementation owner should record changes in an architecture decision record before dependent work begins.

| ID | Assumption | Why it matters / decision deadline |
| --- | --- | --- |
| A01 | Canada-first, English-first, adults 18+, CAD default; expandable country/currency/locale fields | Governs privacy review, content, food catalog and store distribution; confirm in discovery |
| A02 | One active household per user in MVP, including a household of one; owner and member roles | Avoids a complicated account switcher while preserving household-scoped data |
| A03 | Shared pantry, shared cooking records, private targets and food diary | Prevents household membership from exposing nutrition history |
| A04 | MVP offers manual calorie/protein/carbohydrate/fat goals; no automated weight-loss prescription | Avoids collecting body measurements that the first use case does not need |
| A05 | Manual/image ingredient entry in MVP; reviewed receipt import in Cycle 2 | Receipt normalization and reliable quantities substantially increase scope |
| A06 | No payments or ads in MVP; test a household subscription after evidence of repeat use | Establish value before introducing billing; prices are undecided |
| A07 | Pilot 100–300 households; initial sizing envelope 10,000 registered users and 1,000 daily active users | Capacity test assumptions, not a growth forecast |
| A08 | Basic read-only offline access; online writes for shared inventory and cooking confirmations | Keeps shared stock consistent; full offline synchronization is a later feature |
| A09 | Staff publish a reviewed catalog of about 150 recipes for launch | Content and licensing are independent critical-path work |
| A10 | Managed Canadian primary database and nearby API hosting; external AI may process abroad | Canadian hosting alone does not establish end-to-end residency |
| A11 | Allergy exclusions supported as ingredient constraints; no claim of certified allergen safety | Unknown ingredients, brands and cross-contact remain important limitations |

Open before development: confirm launch countries, beta operating budget, catalog ownership, whether non-recipe food logging is sufficient for early users, and how much ongoing pantry upkeep users accept. The current defaults allow design to proceed; geographic/legal and content rights decisions are release gates.

## 2. Product definition

### Vision

CookCircle helps home-cooking households decide what to make using the food they already have while respecting each person's nutrition goals. It reduces the effort of moving between a pantry list, a recipe app and a food diary. Over time, cooking becomes a shared activity people record, learn from and celebrate with friends. Its advantage must be demonstrated through an easier household workflow, rather than the presence of AI alone.

### Core user value

1. Find a realistic meal quickly, with clear missing ingredients and portion-level macros.
2. Use existing and time-sensitive ingredients while keeping household stock reasonably current.
3. Record actual intake without repeatedly entering the same homemade recipe.

### Competitive challenge

SuperCook already offers ingredient-based recipe discovery [S17]. Samsung Food advertises pantry, meal planning and nutrition features [S18]. MyFitnessPal offers calorie and macro tracking [S19]. Consequently, “recipes + AI + macros” is insufficient differentiation.

**Product hypothesis:** a low-effort shared pantry, cooking-to-portion workflow, and suggestions that balance remaining macros with existing ingredients are useful enough to replace a fragmented routine. Validate this with 15–20 target households before investing in a public community. These are proposed differentiators, not claims that competitors lack all such capabilities.

### Product principles

- First useful recommendation before account creation using a small bundled demo catalog; sign-in required to save or share household data.
- Ask about allergies/exclusions explicitly before personalized recommendations; allow “none” and later correction.
- Progressive onboarding: ingredient selection and meal context first; quantities, macro goals and household invites when relevant.
- A swipe is optional. Every action also has a labeled button and accessible focus target.
- Never infer eating from cooking, or available stock from a receipt alone.
- Prefer truthful “quantity unknown” to a fabricated number; label estimates and missing nutrition data.
- Hard exclusions cannot be relaxed to fill a recommendation screen. Explain conflicting constraints.
- Recommendation explanations cite application facts: “uses your spinach” or “estimated 32 g protein per portion.”
- No guilt-based calorie streaks, extreme dieting nudges or public weight-loss rankings.
- Core recipe discovery must work when an AI provider is unavailable.

### Goals and measurement

All values below are **proposed validation targets**, not established performance or business outcomes. Review after the first four weeks of beta.

| Metric | Definition | Proposed pilot target |
| --- | --- | --- |
| Activation | New household adds 5 ingredients and selects a recipe within 24 hours | At least 60% |
| Time to useful choice | Median time from completed minimum onboarding to first selected recipe | Under 3 minutes |
| Weekly value | Activated household confirms at least 2 cooking activities during a week | At least 40% by week 4 |
| Four-week return | Activated household has a meaningful pantry, cooking or intake action in week 4 | At least 30% |
| Portion logging adoption | Cooking activities with at least one personal intake entry | At least 40%; diagnostic rather than mandatory use |
| Inventory upkeep | Median active pantry-maintenance effort reported in diary study | Under 5 minutes/week |
| Recommendation usefulness | Users marking at least one of first 5 shown recipes cookable now | At least 70% in moderated beta |

North-star measure: **weekly household cooking activities confirmed from pantry-based recommendations**. Track nutrition adoption separately so the app can detect whether it serves both stated needs.

Food waste reduction and cash savings require a baseline and measurement study. Initially report confirmed ingredient usage and user-recorded discard amounts. Do not translate every meal into “money saved” or claim a causal waste reduction from engagement alone.

### MVP non-goals

Public social feed; user-published recipe marketplace; direct messages; full monthly meal optimization; grocery account linking; payments; barcode-based branded-food coverage guarantees; photo-only portion measurement; automatic therapeutic diets; micronutrient deficiency detection; wearables; children’s nutrition profiles; automated pantry depletion; autonomous purchases; foundation-model training; multi-region active-active deployment.

## 3. Discovery and validation before implementation

Run three focused discovery rounds with the product owner and target households. Ask a further question only when the defaults below are unacceptable or evidence changes the design.

| Round | Activity | Architectural consequence |
| --- | --- | --- |
| 1: Household routine | Observe shopping, cooking, leftovers and food logging in 15–20 households | Determines whether quantities, shared pantry and quick food logging are viable |
| 2: Interactive prototype | Test image selection, recipe cards, “Cooked” confirmation and personal portion logging with 8–10 adults | Validates screen flow before infrastructure or AI investment |
| 3: Technical spikes | Test native sign-in/deep links, nutrition mapping, catalog rights, concurrent stock updates and a model benchmark | Resolves high-risk implementation choices before full build |

Prototype both a five-card swipe chooser and a short recipe list; choose using completion time and perceived usefulness. Test a sample receipt separately. Determine whether users distinguish “Skip today” from “Dislike,” and whether they will confirm ingredient consumption.

Do not force demographics into onboarding. Cuisine tastes, restrictions, time, equipment and ingredients are more immediately relevant than date of birth, ethnicity or detailed body measurements.

## 4. Release cycles and scope boundaries

| Capability | MVP / Cycle 1 | Cycle 2 | Cycle 3 | Cycle 4 | Cycle 5 |
| --- | --- | --- | --- | --- | --- |
| Native apps and private household | Yes | Improve invites | More household controls | Multiple households if needed | Maintain |
| Image/manual pantry | Yes | Barcode/receipt review | Pantry reconciliation tools | Grocery account imports | Advanced stock prediction, user-confirmed |
| Calorie/macros | Personal goals, recipe portions and quick food entries | Better branded foods and weekly summaries | Optional privacy-controlled achievements | Health integrations after review | Personal models if justified |
| Recommendations | Today, bounded recipe ranking | Weekly plans and shopping list | Community recipes after review | Monthly planning if evidence supports | Learned ranking |
| Cooking history | Household cooking and private intake | Leftover batches and recipe variants | Social cook log and recipe publishing | Advanced creator tools | Maintain |
| Community | Native share sheet for a rights-cleared recipe link | Small private sharing pilot | Profiles, follows, feed, reactions, comments, report/block | Managed friend chat | Personalized discovery |
| Commerce | None | None | Subscription experiment if validated | Grocery handoff/affiliate shopping | Checkout only with partners and operating capacity |
| AI | Optional ranker and grounded explanation | Receipt extraction; bounded substitutions | Moderation assistance | Planning helpers | Own ranking model or task-specific tuning |

### Cycle gates

**Cycle 0 — Validate:** approved prototype, feasible nutrition mapping, rights-cleared starter content, and a tested native auth flow. A model benchmark may conclude that deterministic ranking alone is enough.

**Cycle 1 — MVP:** both stores have accepted builds; all critical privacy and inventory tests pass; owned catalog is usable; account deletion works; recovery drill succeeds; pilot instrumentation is available. All MUST requirements in section 6 apply.

**Cycle 2 — Pantry automation and planning:** receipt review accuracy is acceptable on the intended retailers and languages; users confirm import; weekly plans represent proposed use rather than actual consumption. Meal-plan reservations cannot make stock negative.

**Cycle 3 — Cooking community:** content rights workflow, report/block, moderation queue, staff coverage, appeals and abuse monitoring work before public posting. Launch a chronological following feed before an engagement-optimized feed.

**Cycle 4 — Chat and commerce:** operational owner for abuse and transactions; selected provider meets privacy and residency requirements; billing/refund rules documented; clear merchant responsibility. No retailer credentials stored or scraped.

**Cycle 5 — Proprietary intelligence:** lawful consented labels, sufficient repeat usage, held-out evaluation, deletion lineage and measurable benefit over baseline. This is evidence-gated and has no fixed date.

### Planning estimate

**ARCHITECT ASSUMPTION:** MVP needs approximately 50–70 engineer-weeks including mobile, backend, admin, core tests, deployment and hardening. With 4 developers, allow roughly 14–20 calendar weeks; with 2, roughly 26–36 weeks. These are planning estimates, not delivery promises. Content production, design, nutrition review, hiring and store review may add elapsed time.

For a faster release, narrow to a household of one, recipe-only nutrition logging and 80 reviewed recipes; this changes the product promise and requires a product decision. Do not silently remove macro tracking or shared pantry to meet a date.

Suggested sequence: discovery/spikes → identity and catalog → pantry → recommendation chooser → cooking/portion logging → operational admin/privacy → device QA and beta → stores. Public social and receipts do not sit on the MVP critical path.

## 5. Users, roles and permissions

| Actor | Allowed | Not allowed |
| --- | --- | --- |
| Guest | Bundled demonstration recipes and local ephemeral choices | Server-side pantry, personal diary, household access |
| Household member | Read/edit shared pantry; choose recipes; confirm cooking; manage own private goals, diary and saves | Other members’ goals/intake; invite management or ownership transfer |
| Household owner | Member actions; invite/remove adults; rename household; transfer ownership | Automatic access to member nutrition logs |
| Content editor | Review/publish catalog, ingredient mappings and image rights | Read household pantry or nutrition logs |
| Support agent | Account metadata and user-approved diagnostic package; audited issue handling | Unrestricted pantry/diary browsing or user impersonation |
| Operations admin | Deployment/configuration and limited audited operational tools | Routine unrestricted product-data access |
| Moderator, later | Reported public content and contextual abuse evidence | Private calorie diary or household pantry |

Ownership transfer is required before the last owner leaves unless the household is being deleted. Member removal revokes household access immediately. Private diary history remains with its user; the shared cook record retains a valid household record with redacted personal attribution where appropriate. Final retention rules require privacy review.

Invites use single-use expiring tokens, verified matching email and explicit acceptance. Rate limit invites; do not enumerate whether an email belongs to an account. One active household per user is enforced in MVP, with archived memberships retained only as needed.

## 6. MVP functional requirements and acceptance criteria

MUST = release blocking. SHOULD = include unless an explicit scope decision removes it. Each requirement has a stable ID for tasks and tests.

### FR-01 — Identity and account lifecycle — MUST

Support Apple sign-in, Google sign-in and verified email one-time-code authentication through a managed auth provider. No homemade password store. Validate native redirect/deep-link behavior on development and release builds. Verify provider tokens on the backend; link identities only after reauthentication, not merely because emails match.

Acceptance: user can sign up, re-enter an existing account and sign out on both platforms; expired codes fail; revoked session cannot access the API after the specified revocation window; duplicate provider identity cannot create two disconnected diaries; deletion can be initiated in the app and via a public web endpoint. Account deletion includes uploaded media and processors where applicable [S6, S7].

### FR-02 — Household — MUST

Create a household of one automatically after sign-in. Owner can invite an adult and transfer ownership. Household size selects recipe yield defaults, not every member’s consumed portion. Member dietary exclusions are voluntarily shared into a household cooking-constraint profile, without exposing private health history or macro targets.

Acceptance: an outsider cannot retrieve or mutate stock by guessing an ID; removal revokes access; a member can keep private targets; conflicting exclusions produce an explanation and optional separate-meal suggestion, never a silent relaxation.

### FR-03 — Pantry capture and correction — MUST

Select ingredients from labeled pictures grouped by category, use typeahead search and aliases, edit quantity/location, or mark “I have this; amount unknown.” Distinguish rice/raw rice/cooked rice and actual stock lots where necessary. Quantities normalize to grams, millilitres or count using verified conversion metadata.

Acceptance: image and text selection create the same canonical ingredient; unknown quantity remains unknown; two spinach purchases can have separate dates; users can correct or remove stock; pantry presence does not imply enough stock; duplicate taps do not create duplicate lots unintentionally. Oil, salt and spices must be confirmed as staples rather than assumed.

Optional date fields: purchased date, label date, date type and opened date. “Use soon” is a priority heuristic, not a safety certification. Do not invent expiry dates or recommend consuming questionable food.

### FR-04 — Personal goals and meal context — MUST

User may set calorie and macro goals in grams, skip targets or choose simple “more protein” preference. Store versioned effective dates. Collect time available, servings and optional cuisine/equipment filters at recommendation time. Calories are per person; recipe yield is household servings.

Acceptance: macros remain optional; targets can change without rewriting past logs; invalid/negative values fail; gram-based targets may differ from the calorie goal and UI explains the approximate 4/4/9 relationship without overwriting supplied food energy. No extreme target is suggested by the app. Clinician-managed and medical diets are outside MVP support.

### FR-05 — Today’s recipe recommendations — MUST

Return up to 5 diverse catalog recipes. Display time, yield, estimated per-portion calories/protein/carbs/fat, quantity-aware ingredient coverage, missing items, use-soon ingredients and a reason. Offer two modes: “use what we have” and “allow a few missing ingredients.” Ranking balances the requester’s preferences with shared cooking restrictions; other members’ private macro goals are not used without their explicit participation.

Acceptance: excluded ingredients and unknown allergy compatibility are not presented as compatible; no candidate returns an honest empty state; presence-only stock is labeled “check amount”; changing constraints invalidates old results; AI failure returns deterministic results; hard exclusions cannot be overridden by AI.

### FR-06 — Choice interaction and feedback — MUST

Actions: Cook this, Save, Skip today, and explicit Dislike/Hide with optional reason. Swipe right may save and swipe left may skip; label the meanings and allow undo. Swipe actions never confirm consumption, stock deduction, payment or publishing.

Acceptance: visible buttons perform identical actions; undo does not erase audit history but reverses effective preference; skipping does not become a permanent dislike; feedback references the exact shown recipe/version and impression; repeats are limited within a session.

### FR-07 — Recipe detail and cooking mode — MUST

Show rights-cleared steps, ingredient amounts, source, nutrition assumptions, original yield and selected yield. Scaling is deterministic. Support large readable steps and optional local timers. Preserve selected recipe version for cooking and logs. No unreviewed AI-created recipe enters the MVP trusted catalog.

Acceptance: doubling yield doubles mapped ingredient amounts; missing unit conversion prevents a false exact result; nutrition updates with portion size; backgrounding does not lose timer end time; source attribution remains visible. Timer notifications are optional, permission denial does not break the recipe.

### FR-08 — Confirm cooking and inventory changes — MUST

“Cooked this” opens a review of actual ingredients used and batch yield. Nothing is deducted by selecting or viewing a recipe. User confirms editable deductions, substitutes, unavailable quantities and optional waste. Deduct known stock transactionally; leave unknown stock as “verify remaining.” Cooking produces a household batch record but does not mark everyone as having eaten.

Acceptance: two concurrent cooks cannot deduct the same last 200 g twice; retries return the same result; insufficient stock returns a reviewable conflict; failed writes create no half-finished cook; undo adds a compensating transaction; personal diary remains unchanged unless the user explicitly logs intake.

### FR-09 — Personal portion and other-food logging — MUST

Log an actual portion of a cooked batch by servings or known weight; support multiple eating occasions. Include basic food search from the licensed nutrition catalog and manual calorie/macro entries so totals can include meals/snacks outside recommended recipes. Users may use recommendations without a complete diary.

Acceptance: if a batch has 4 portions and user logs 0.5, only that amount enters their diary; household cook is logged once; later eating does not consume raw pantry ingredients again; an externally cooked/manual food entry does not mutate pantry; amendments preserve a version/audit record; displayed totals include only active consumed entries for the user’s local date.

Do not display “calories remaining” as a comprehensive dietary fact when the user has not logged all food. Label it “based on logged intake.” Planning and consumed totals must be visually distinct.

### FR-10 — History, savings and sharing — SHOULD

Show household cooking history and private nutrition day view. Native share sheet distributes a public link to a rights-cleared catalog recipe; it must exclude pantry contents, personal targets and diary data. Confirmed use-soon ingredient usage can be counted; show cost only when source, quantity and currency are available.

Acceptance: recipe link works without revealing a user; no unsupported “you saved $X” claim; deleted/revoked content has a controlled landing state. Household purchasing spend is not the same as the cost of missing ingredients or verified savings.

### FR-11 — Preferences, reminders and accessibility — MUST

Settings include exclusions, private targets, household membership, units, local time zone, data permissions, sign-out and deletion. Opt-in reminder notifications are SHOULD; email verification/invites are transactional. Quiet hours and channel opt-outs apply.

Acceptance: notification denial leaves core functionality intact; reminders contain no calories or sensitive diet detail on the lock screen; screen readers identify recipe cards and actions; large text does not hide confirmation controls; reduced motion disables unnecessary card animation.

### FR-12 — Staff operations and content quality — MUST

A protected admin web interface can draft/review/publish recipes, version ingredients/nutrition mappings, remove unsafe content, view ingestion errors, manage provider kill switches and examine redacted service health. Recipe publication requires valid rights, nutrition mapping coverage and review status. Staff MFA and role separation are mandatory.

Acceptance: editor cannot read user diary; withdrawal of a recipe prevents new recommendations; historical nutrition snapshots remain stable subject to licensing/privacy obligations; every privileged edit is audited; support can resolve an account issue without broad personal-data access.

## 7. UX architecture and interactive behavior

### Navigation

Four MVP tabs: **Today**, **Kitchen**, **My intake**, **History**. Settings live under the profile control. Add **Community** only when Cycle 3 is operating; do not launch empty social tabs.

### First-session flow

1. Show the value promise and optional demo using sample ingredients.
2. Choose ingredient pictures or search; 5 ingredients suggested, not a hard gate.
3. Ask exclusions/allergies explicitly and let user choose “none”; choose time/servings.
4. Show demo/local recipe choices with missing-amount warnings.
5. Request account creation when saving, building a real household pantry or logging intake.
6. Offer targets and household invite after the first useful selection. Both are skippable.

Demo data must not persist as if it were real household stock. After sign-in, offer an explicit “add these selected ingredients” confirmation and reconcile conflicting pantry state.

### Daily journey

Today shows logged intake, optional remaining goal context, available cooking time and use-soon items. Recipe cards explain coverage and portion macros. Selecting opens detail; cooking confirmation records stock use; “Log my portion” remains a separate personal step.

### Required states

| Situation | UI behavior |
| --- | --- |
| Empty pantry | Starter categories, manual search, and browse recipes; no forced receipt upload |
| No matching recipe | Explain constraints; offer more time, different portion, separate meal or shopping mode; never relax allergy exclusions |
| Quantity unknown | “You have this; check amount” and an easy update control |
| Stale/shared stock changed | Refresh and highlight conflict before confirmation |
| AI timeout | Keep deterministic recipes; omit unavailable explanation or use a fact template |
| Unknown nutrition | Display missing values as unknown; omit from exact macro matching and totals requiring them |
| Offline | Cached recipe detail and saved selections with visible timestamp; disable inventory writes |
| Intake diary incomplete | “Totals reflect logged food”; avoid definitive claims about the whole day |
| Permission denied | Continue manual entry and in-app timers without repeated prompts |

Use mobile accessibility conventions: at least 44 pt iOS / 48 dp Android intended touch targets, meaningful labels, sufficient contrast, text enlargement and non-gesture alternatives. Use WCAG 2.2 AA principles for admin/support web and relevant mobile interactions; web criteria alone are not a complete native accessibility test [S8].

## 8. Nutrition, pantry and cost domain rules

### Nutrition computation

Canonical ingredient records distinguish food state and brand where relevant. Store nutrient values with units, basis quantity, source/version and mapping confidence. A recipe maps each amount to an edible mass using an ingredient-specific conversion; volume-to-mass needs density, and “one onion” needs a measured/estimated size with provenance.

For each ingredient: `nutrient contribution = edible grams × nutrient per 100 g / 100`. Recipe totals are the sum of mapped ingredients with explicit assumptions about oil retention, draining and cooking yield. Per-serving totals are batch totals divided by verified recipe yield. A logged gram portion is its weight fraction of an actual recorded cooked batch weight; if batch weight is unknown, use declared servings and label that estimate.

Store supplied food energy as the primary source. The 4 kcal/g protein, 4 kcal/g carbohydrate and 9 kcal/g fat relationship is a consistency aid, not an exact replacement for source energy; fibre, sugar alcohols, rounding and food definitions can differ. Missing nutrients are null, never zero. Store source version and rounding rules with snapshots. Round only for display, not intermediate sums.

MVP exact-goal ranking requires complete calories/protein/carbs/fat mappings for the offered portion. A recipe with incomplete macros may be browsed with warnings but cannot claim a macro match. Vitamins/minerals are later estimates only; ingredient coverage does not diagnose deficiencies. A dietitian/content reviewer should approve calculation assumptions and test recipes before launch.

### Pantry semantics

- Pantry lots represent purchases/available stock; multiple lots can share one ingredient.
- Store quantity as a nullable Decimal and dimension as mass, volume or count. Presence-only lots may be “available/verify/empty.”
- Recipe matching separates ingredient presence, amount sufficiency and substitution compatibility.
- User confirmation is the only MVP trigger for consumption/deduction. Raw stock is used once when cooking a batch.
- Stock movements are append-only with corrections; a cached balance is updated in the same transaction.
- Label dates retain their type. An expired date removes a lot from automatic “cook now” suggestions pending user review; it does not establish whether a food is safe or unsafe by itself.
- Save purchased/opened timestamps and uncertainty. Do not present automatically predicted dates as packaging facts.

### Cost semantics

Actual purchase price and quantity can estimate per-unit ingredient cost. Missing price means unknown. Preserve original currency and provenance; do not sum currencies without a dated conversion. Estimated missing-ingredient cost, household spend and user-verified savings are different measures. Do not advertise cheapest local shopping without retailer/location/price evidence.

## 9. Framework evaluation and reuse plan

Capability statements below are grounded in official documentation; selection and tradeoffs are architect recommendations. Resolve exact stable versions and compatibility in Cycle 0, then commit lockfiles and an ADR. No invented “latest” version is required by this specification.

### Platform/backend options

| Option | Advantages for this product | Limitations | Decision |
| --- | --- | --- | --- |
| Expo + React Native + TypeScript | Shared iOS/Android implementation, native ecosystem, build/update tooling [S1] | Native permissions, store releases and dependency compatibility still need device testing | Recommended |
| Flutter | Shared native UI and good consistency | Adds Dart expertise and less reuse of a React-oriented team | Viable if team already knows it; not selected |
| Separate Swift/Kotlin apps | Maximum platform control | Two UI implementations and greater staffing burden | Defer unless native requirements demand it |
| Web/PWA first | Fast web delivery | Does not meet confirmed native launch scope by itself | Admin/support web only |
| FastAPI + Pydantic + SQLAlchemy/Alembic | Python domain/model tooling; validation and OpenAPI support [S3] | Two languages; disciplined DB transactions needed | Recommended |
| NestJS + TypeScript + Prisma | Single-language team and mature server patterns | Python ML work may become a separate service | Alternative if team is strongly TypeScript-only |
| Supabase Edge Functions only | Fewer managed components for simple CRUD | Complex pantry transactions and model/background workloads still require careful design | Useful selectively; not the primary domain API |

### Recommended implementation building blocks

| Responsibility | Reuse | Product-specific work |
| --- | --- | --- |
| Mobile navigation/build | Expo Router, EAS Build; compatible EAS Update [S1, S15] | Today/Kitchen/Intake flows and release channels |
| UI/interaction | React Native primitives or a vetted accessible component kit; Reanimated/Gesture Handler for optional cards | Accessible button equivalents, ingredient gallery and serving editor |
| Server state | TanStack Query [S16] | Query keys scoped to user/household and version-based invalidation |
| Local state | Small React state store; Zustand only if needed | Temporary chooser state, no duplicate backend state model |
| Forms | React Hook Form + Zod | Target/quantity validation and clear unit errors |
| Device secrets/cache | Expo SecureStore; SQLite only for approved cache [S20] | Token handling, cache expiry and purge on logout |
| Identity/database/media | Supabase Auth, Postgres and private Storage [S2] | Household authorization, constrained stock mutations, content rights |
| Python domain API | FastAPI, Pydantic, SQLAlchemy, Alembic | Nutrition engine, inventory transactions and recommendation service |
| Background work | Postgres jobs/outbox and a worker from the API image | Retry-safe invites, reminders, exports and later receipt jobs |
| Search | PostgreSQL full-text search/trigram aliases | Ingredient normalization and structured filters |
| Nutrition data | USDA FoodData Central, rights-cleared local import [S4] | Food-state matching and verified conversions |
| Recipe source | Owned/commissioned reviewed recipes first | Editorial review, photos, source and withdrawal workflow |
| AI calls | Official provider SDKs behind internal typed interfaces | Task routing, validation, cost caps, eval harness |
| Observability | OpenTelemetry + Sentry or chosen equivalent | Redaction, product metrics and operational alerts |
| Mobile E2E | Maestro [S9] | Core household/portion/device scenarios |
| Backend testing | pytest, Hypothesis, real PostgreSQL containers | Concurrency, tenant isolation and nutrition invariants |
| Admin web | Next.js/React with accessible components, or small Django admin if adopted as an explicit alternate | Editor roles and reviewed publication workflows |
| Deployment | Container platform, GitHub Actions, infrastructure as code | Configured environments, backups, release gates |

Use one admin implementation; do not add Django alongside FastAPI solely for a dashboard without assessing maintenance. Prefer a small Next.js admin using the same protected domain API. No Kubernetes, Kafka, vector database, LangChain/LangGraph workflow engine, GPU cluster or separate microservices are required by the MVP.

### Recipe API and data-rights decision

USDA documents FoodData Central as public-domain/CC0 data [S4]; that supplies nutrition data, not rights to arbitrary recipe prose or images. Start with owned or commissioned recipes and licensed image assets. Record rights at recipe version level.

Spoonacular’s published terms restrict competing use and storing recipe detail/derived data, with limited caching exceptions [S5]. Its standard terms are unsuitable as an assumed persistent training/offline catalog. A negotiated agreement might change this; obtain explicit rights before adoption. An API subscription does not automatically grant model-training rights. Evaluate other recipe vendors against storage, display, attribution, derivative use, training, deletion and termination requirements before choosing.

## 10. System architecture

### Deployment units

1. Expo native app for iOS/Android.
2. Small admin/support website, including privacy, recipe-share landing and account-deletion request pages.
3. FastAPI domain API, a modular monolith.
4. Background worker using the same versioned container image and domain code.
5. Supabase managed auth, Postgres and private media storage.
6. Optional external AI/nutrition adapters accessed only by API/worker.

### Logical modules

Identity/households; ingredient/catalog; pantry; nutrition; recommendations; cooking/intake; notification/privacy jobs; staff administration. Add social, messaging and commerce modules only in their cycles. Modules own tables and services with explicit interfaces; avoid inter-module HTTP within one process.

### Architecture diagram

```mermaid
flowchart TD
    M["iOS / Android app"] --> A["FastAPI domain API"]
    U["Admin / support web"] --> A
    M --> H["Managed authentication"]
    A --> D["PostgreSQL"]
    A --> S["Private media storage"]
    A --> P["AI / nutrition adapters"]
    W["Background worker"] --> D
    W --> P
    W --> N["Notifications / email"]
```

### Trust and authorization boundaries

Mobile uses managed auth to obtain tokens. API verifies signing key, permitted algorithm, issuer, audience, expiry and user state; never trusts a body-supplied `user_id`. Database is accessed only through restricted API/worker roles for domain data. Application tables live in a private schema, unavailable through public generated REST endpoints.

Use a non-owner, non-BYPASSRLS database role for API queries. After token verification, set transaction-local authenticated user context; RLS and domain authorization both enforce household and owner scopes. Connection pooling must clear context between transactions. Migration/maintenance roles are separate. A service-role credential must never ship in a mobile app. Supabase documents RLS mechanisms, but policies still need product-specific design and tests [S2].

API checks private object ownership before issuing short-lived storage upload/read URLs. Managed auth and storage may have vendor-specific regional behavior; include them in the residency/data-flow review. Canadian DB region availability is documented, but do not infer all processors stay in Canada [S21].

### Synchronous versus background work

Interactive pantry and cook mutations are short transactions. Deterministic recommendation retrieval is synchronous. Optional AI explanations have a strict deadline and never hold a DB transaction open. Exports, invites, reminder sends and receipt analysis run as retryable jobs. Worker leases use `FOR UPDATE SKIP LOCKED`; expired leases retry; dead-letter jobs require operational review. Outbox writes occur in the same transaction as their domain event.

MVP uses polling/invalidation on app foreground and after household writes. Push is a hint to refresh, never the source of truth. WebSockets are unnecessary for stock correctness. Chat later introduces persistent messages, delivery/read states and real-time transport through a managed provider or a separately justified service.

## 11. Separate database schema specification

This section defines the logical schema to turn into reviewed migrations. The SQL snippets illustrate critical invariants; they are not a complete production migration. Build only MVP tables now. Future tables below are design reservations, not required empty infrastructure.

### Conventions

- PostgreSQL UUID primary keys; `created_at`/`updated_at` as UTC `timestamptz` where relevant; optimistic `version` integer on shared mutable records.
- Store dates for day-based user values and label dates; store a time-zone snapshot where local day matters.
- Quantities/nutrients use Decimal-backed `numeric`, not binary floating point. Money uses minor-unit integers plus ISO currency and quantity basis.
- Foreign keys required unless a deliberate immutable historical snapshot outlives the referenced object. Explicit deletion policy per relationship.
- Private ownership scopes use `user_id`; shared scopes use `household_id`; catalog records use review/publication scope.
- Core joins are relational. JSONB is limited to versioned nutrition snapshots, audit deltas and validated provider payload metadata; no opaque whole-pantry blobs.
- No raw tokens, provider secrets or full receipt text in ordinary analytics tables.

### MVP identity and privacy tables

| Table | Key fields / relationships | Constraints and access |
| --- | --- | --- |
| `profiles` | `id` PK/FK managed auth user, `display_name`, `locale`, `time_zone`, `country`, `unit_system`, `status` | User edits own profile; private by default; country not exact location |
| `households` | `id`, `name`, `default_servings`, `currency`, `time_zone`, `version`, `pantry_revision`, `archived_at` | Active members read; owner manages; increment pantry revision on each committed stock change; no private goals stored here |
| `household_members` | `household_id`, `user_id`, `role`, `status`, `joined_at`, `left_at` | Composite PK; partial unique index for one active household/user; owner cannot be orphaned |
| `household_invites` | `id`, `household_id`, `email_digest`, encrypted delivery address, `token_hash`, `expires_at`, `accepted_at`, `invited_by` | Token unique, expiring and single-use; owner-only; purge expired invitation data |
| `diet_preferences` | `user_id` PK, `diet_tags`, `disliked_ingredient_ids`, `preferred_cuisines`, `version` | User-private; no diagnosis inferred |
| `user_exclusions` | `user_id`, `ingredient_or_allergen_id`, `kind`, `share_for_household_cooking`, `created_at` | Unique exclusion/user; structured allergy/exclusion only; household view exposes approved constraint only |
| `household_constraints` | `household_id`, `constraint_id`, `source_member_id`, `kind`, `status` | Derived from explicitly shared exclusions; limited household cooking view; no target/intake access |
| `nutrition_targets` | `id`, `user_id`, `effective_from`, `effective_to`, `kcal`, `protein_g`, `carb_g`, `fat_g`, `source` | Private; nonnegative values, optional fields; no overlapping effective ranges |
| `consent_events` | `id`, `user_id`, `purpose`, `policy_version`, `decision`, `recorded_at` | Append-only consent/revocation evidence; separate optional analytics/training purposes |
| `privacy_requests` | `id`, `user_id`, `kind`, `status`, `requested_at`, `due_at`, `completed_at` | User sees own status; restricted worker processes; no public download link |

### MVP food and recipe catalog tables

| Table | Key fields / relationships | Constraints and access |
| --- | --- | --- |
| `ingredients` | `id`, `canonical_name`, `food_state`, `category`, `review_status`, `image_asset_id`, `version` | Staff-controlled; canonical ID stable across aliases |
| `ingredient_aliases` | `id`, `ingredient_id`, `locale`, `normalized_alias` | Unique normalized alias/locale/context or disambiguation; search index |
| `allergens` and `ingredient_allergens` | Allergen ID/name; ingredient/allergen links, `status`, `source`, `reviewed_at` | Unknown status supported; no certification inferred from absence |
| `food_sources` | `id`, `provider`, `external_id`, `data_version`, `food_state`, `basis_amount`, `basis_unit`, `rights_class`, `imported_at` | Unique provider/external ID/version; original nutrient data only if storage rights allow |
| `food_nutrients` | `food_source_id`, `nutrient_code`, `value`, `unit`, `basis_amount` | Composite uniqueness; missing is absent/null, not zero |
| `ingredient_food_mappings` | `ingredient_id`, `food_source_id`, `confidence`, `method`, `reviewed_by`, `valid_from` | Versioned reviewed mapping; raw/cooked state must match |
| `unit_conversions` | `ingredient_id`, `from_unit`, `to_unit`, `factor`, `food_state`, `source`, `uncertainty`, `version` | Positive factor; ingredient-specific density/count weights |
| `recipes` | `id`, `owner_type`, nullable `author_id`, `current_version_id`, `visibility`, `status` | Published catalog only for general recommendations; status withdrawal supported |
| `recipe_versions` | `id`, `recipe_id`, `version_number`, `title`, `steps`, `yield_servings`, `yield_weight_g`, `time_minutes`, `equipment`, `rights_id`, `nutrition_snapshot`, `review_state` | Immutable published version; unique recipe/version; positive yield; rights and mapping required |
| `recipe_ingredients` | `id`, `recipe_version_id`, `ingredient_id`, `amount`, `unit`, `edible_grams`, `mapping_id`, `optional`, `preparation_note` | Positive amount when known; missing mapping blocks exact macro claim |
| `content_rights` | `id`, `owner`, `source_url`, `license_type`, `display_allowed`, `store_allowed`, `offline_allowed`, `training_allowed`, `attribution`, `expires_at` | Independent permission flags; source URL alone grants no rights |
| `media_assets` | `id`, `owner_user_id` or `content_rights_id`, `storage_key`, `purpose`, `visibility`, `scan_state`, `retention_until` | Exactly one ownership context; private default; purpose-limited access |

### MVP pantry, cooking and nutrition tables

| Table | Key fields / relationships | Constraints and access |
| --- | --- | --- |
| `pantry_lots` | `id`, `household_id`, `ingredient_id`, `quantity`, `base_unit`, `presence_state`, `location`, `purchased_on`, `label_date`, `label_date_type`, `opened_on`, `unit_cost_minor`, `currency`, `version` | Quantity nullable or nonnegative; approved unit dimension; active member scope |
| `inventory_movements` | `id`, `household_id`, `pantry_lot_id`, nullable `quantity_delta`, `unit`, `kind`, `before_presence`, `after_presence`, nullable `cook_event_id`, `actor_id`, `operation_key`, `created_at`, nullable `reverses_id` | Append-only; operation/line unique; positive additions/negative consumption; unknown quantities use a state adjustment with null delta |
| `cook_events` | `id`, `household_id`, `actor_id`, `recipe_version_id`, `cooked_at`, `servings_made`, `batch_weight_g`, `nutrition_snapshot`, `status`, `operation_key` | Positive yield; unique household/operation; household batch distinct from individual intake |
| `cook_ingredient_usage` | `id`, `cook_event_id`, `ingredient_id`, nullable `pantry_lot_id`, `actual_amount`, `unit`, `nutrition_mapping_id`, `source` | Actual confirmed ingredients; supports outside-pantry ingredients and substitutions |
| `intake_entries` | `id`, `user_id`, nullable `cook_event_id`, nullable `food_source_id`, `entry_kind`, `quantity`, `unit`, `consumed_at`, `local_date`, `time_zone`, `nutrition_snapshot`, `status`, `operation_key` | Private; exactly valid source per kind; duplicate operation prevented; consumed portions do not rededuct raw stock |
| `intake_revisions` | `id`, `intake_entry_id`, `actor_id`, `previous_snapshot`, `new_snapshot`, `reason`, `created_at` | Private audited amendments; cannot rewrite another member’s intake |
| `saved_recipes` | `user_id`, `recipe_id`, `saved_at` | Composite PK; private; resolves current available recipe or withdrawn state |

### MVP recommendation and operational tables

| Table | Key fields / relationships | Constraints and access |
| --- | --- | --- |
| `recommendation_sessions` | `id`, `user_id`, `household_id`, `context_hash`, `pantry_version`, `target_version`, `catalog_version`, `policy_version`, `provider_model`, `created_at`, `expires_at` | User-scoped; minimal feature snapshot; audit/reproducibility without unlimited sensitive prompt retention |
| `recommendation_impressions` | `id`, `session_id`, `recipe_version_id`, `rank`, `scores`, `explanation_facts`, `shown_at`, nullable `experiment_id` | Unique session/rank; persist actual exposure, not just generated candidate |
| `recommendation_feedback` | `id`, `impression_id`, `user_id`, `action`, `reason`, `created_at`, `reverses_id` | Controlled action enum; user-owned; append-only effective reversal |
| `idempotency_keys` | `user_id`, `route_scope`, `key`, `request_hash`, `status`, `response_snapshot`, `expires_at` | Composite unique; key reuse with a different request fails; sensitive responses short-lived |
| `device_tokens` | `id`, `user_id`, encrypted `token`, `platform`, `last_seen_at`, `disabled_at` | User ownership; invalid provider tokens disabled; never product analytics |
| `notification_preferences` | `user_id`, `channel`, `enabled`, `quiet_hours`, `time_zone` | User-private; explicit channel opt-in |
| `jobs` / `outbox_events` | Job/event ID, tenant/user scope, `kind`, validated `payload`, `status`, `attempts`, `available_at`, `lease_until`, `dedupe_key` | Unique dedupe key; restricted worker access; bounded retention and dead-letter state |
| `audit_events` | `id`, `actor_id`, `role`, `resource_type`, `resource_id`, `action`, redacted `delta`, `created_at` | Append-only restricted staff access; no raw food diary or secrets |

### Later-cycle extensions

| Cycle | Tables | Essential design details |
| --- | --- | --- |
| 2 | `receipt_imports`, `receipt_lines`, `receipt_line_reviews` | Private receipt asset, retailer/time, extraction confidence, proposed mapping, user acceptance, duplicate hash; imports never directly become stock |
| 2 | `meal_plans`, `meal_plan_items`, `inventory_reservations`, `shopping_lists`, `shopping_items`, `leftover_batches` | Household planning, recipe versions and target portion; soft reservations distinct from physical stock; leftovers separate from raw ingredients |
| 3 | `public_profiles`, `cook_posts`, `post_media`, `follows`, `reactions`, `comments`, `blocks`, `reports`, `moderation_cases`, `appeals` | Public profile opt-in; referenced recipe/cook separate from private diary; unique follow/reaction; block enforced across discovery and contact |
| 4 | `conversations`, `conversation_members`, `messages`, `message_receipts` or managed-provider ID mappings | Membership authorization, tombstones, attachment scanning, abuse retention and provider ownership |
| 4 | `subscription_entitlements`, `billing_events`, `retailer_connections`, `shopping_handoffs` | Verified store/webhook events, dedupe, revocation/refunds; secret vault references; no raw card data |
| 5 | `training_consents`, `dataset_versions`, `dataset_lineage`, `model_versions`, `model_evaluations` | Permission evidence per example, deletion tracking, no health diary training by default |

### Critical indexes and integrity

```sql
-- Illustrative fragments: column types/tables are defined by reviewed migrations.
CREATE UNIQUE INDEX one_active_household_per_user
  ON app.household_members(user_id) WHERE status = 'active';

CREATE INDEX pantry_by_household_ingredient
  ON app.pantry_lots(household_id, ingredient_id);

CREATE INDEX pantry_date_priority
  ON app.pantry_lots(household_id, label_date)
  WHERE presence_state <> 'empty';

CREATE INDEX intake_by_user_day
  ON app.intake_entries(user_id, local_date, consumed_at)
  WHERE status = 'active';

CREATE UNIQUE INDEX cook_retry_guard
  ON app.cook_events(household_id, operation_key);

CREATE UNIQUE INDEX intake_retry_guard
  ON app.intake_entries(user_id, operation_key);

CREATE INDEX ready_jobs
  ON app.jobs(available_at) WHERE status = 'pending';
```

CHECK constraints: positive yield/portion, nonnegative known balance, valid unit/dimension, valid source combination for intake, known action kinds, valid membership state. Prevent overlapping target dates with a range exclusion constraint or an equivalent transactionally enforced invariant. Enforce no orphaned owner with a membership-management transaction and DB trigger/constraint where appropriate; a row CHECK alone cannot guarantee it.

Cooking transaction: validate active household membership; claim idempotency key; lock selected lots in stable ID order; check versions and normalized stock; create cook batch/usage; write stock movements/update balances and increment household pantry revision; write outbox; commit. Acquire no network/model calls under these locks. All conflicting updates return 409 and a new review state. Membership changes must coordinate with writes so a removed member cannot complete a newly authorized mutation after removal.

An inventory undo does not automatically erase food someone already logged as eaten. If a batch has dependent intake, show the discrepancy and require a separate user-owned diary correction when appropriate. Published catalog edits cannot rewrite those historical nutrition snapshots.

### Data relationships

```mermaid
erDiagram
    HOUSEHOLDS ||--o{ HOUSEHOLD_MEMBERS : includes
    PROFILES ||--o{ HOUSEHOLD_MEMBERS : joins
    HOUSEHOLDS ||--o{ PANTRY_LOTS : owns
    INGREDIENTS ||--o{ PANTRY_LOTS : identifies
    HOUSEHOLDS ||--o{ COOK_EVENTS : records
    RECIPE_VERSIONS ||--o{ COOK_EVENTS : specifies
    COOK_EVENTS ||--o{ INTAKE_ENTRIES : may_source
    PROFILES ||--o{ INTAKE_ENTRIES : privately_logs
```

## 12. API contracts and state transitions

FastAPI generates OpenAPI; generate a TypeScript client in CI and check breaking changes. Treat API schemas as the shared contract, not hand-maintained parallel types. Use `/v1`, cursor pagination, UTC timestamps, local-date fields where needed, bounded page size and structured errors. Do not expose internal model chain-of-thought.

| Endpoint | Method | Contract / scope |
| --- | --- | --- |
| `/v1/me` | GET/PATCH | Own profile and settings |
| `/v1/households` | POST | Create only if no active household; retry safe |
| `/v1/households/{id}/invites` | POST | Owner-only; verified acceptance via separate token endpoint |
| `/v1/households/{id}/members/{user_id}` | DELETE/PATCH | Owner management/transfer flow; no orphaning |
| `/v1/ingredients` | GET | Canonical search/aliases, reviewed imagery, cursor |
| `/v1/households/{id}/pantry-lots` | GET/POST | Active member; known or unknown quantity |
| `/v1/pantry-lots/{id}` | PATCH | Active member; expected version/If-Match |
| `/v1/me/targets` | GET/POST | Private effective-dated goals |
| `/v1/recommendations` | POST | Caller/current household/context; cache-safe bounded request |
| `/v1/recommendations/{session_id}/feedback` | POST | Own valid impression; explicit controlled action |
| `/v1/recipes/{id}` | GET | Public rights-cleared catalog and version |
| `/v1/households/{id}/cook-events` | POST | Confirmed consumption plan, recipe version, actual yield; idempotent |
| `/v1/cook-events/{id}/undo` | POST | Authorized compensating inventory event; review dependent logs |
| `/v1/me/intake` | GET/POST | Own date range/actual portion/manual food entry; idempotent |
| `/v1/me/intake/{id}` | PATCH/DELETE | Private amendment or tombstone; snapshot preserved per retention policy |
| `/v1/me/saved-recipes` | GET/POST/DELETE | Own list |
| `/v1/me/privacy-requests` | POST/GET | Export/deletion; reauthenticate for destructive account action |
| `/v1/admin/recipes/{id}/publish` | POST | Staff editor/reviewer authorization and rights gates |

Example recommendation response:

```json
{
  "session_id": "uuid",
  "mode": "allow_missing",
  "pantry_version": 12,
  "catalog_version": "pilot-1",
  "expires_at": "2026-10-06T18:00:00Z",
  "items": [{
    "impression_id": "uuid",
    "recipe_version_id": "uuid",
    "title": "Chickpea and spinach bowl",
    "portion": {"servings": 1},
    "nutrition": {
      "kcal": 510, "protein_g": 28, "carb_g": 63, "fat_g": 16,
      "status": "estimated", "source_version": "fixture-v1"
    },
    "coverage": {"present": 5, "required": 6, "quantity_status": "partly_unknown"},
    "missing": [{"ingredient_id": "uuid", "name": "lemon"}],
    "reason_codes": ["USES_PRIORITY_INGREDIENT", "PROTEIN_PREFERENCE"],
    "explanation": "Uses your spinach; check your chickpea quantity."
  }],
  "ranking_mode": "deterministic"
}
```

Numbers above are fictional contract fixtures, not measured nutrition for a real recipe. API emits no allergy-safety guarantee field. Error shape: `code`, human-readable `message`, `field_errors`, `retryable`, `request_id`; no stack traces or sensitive payloads. 401 unauthenticated, 403/controlled 404 unauthorized, 409 version/stock conflict, 422 invalid units/goals, 429 quota, 503 core dependency unavailable.

State transitions: recipe `draft → reviewed → published → withdrawn`; cooking `confirmed → reversed` with a compensation; intake `active → amended/voided`; receipt later `uploaded → extracted → needs_review → accepted/rejected`; jobs `pending → leased → succeeded/retry/dead_letter`. Each transition requires an actor, validation and idempotency behavior.

## 13. AI and recommendation architecture

### Deterministic baseline

1. Retrieve eligible, published, rights-cleared recipe versions.
2. Apply hard exclusions, known ingredients, equipment and recipe publication policy. Unknown allergy mapping fails compatibility checks.
3. Compute quantity-aware pantry coverage, missing ingredients, use-soon priority and per-portion nutrition.
4. Score relevant goals, time, taste, pantry utilization and novelty; diversify the top 5.
5. Produce grounded explanation facts. AI may re-rank eligible candidates or paraphrase facts; it cannot add ingredients or change nutrients.

**Initial scoring proposal:** pantry suitability 30%, use-soon priority 20%, requester macro fit 25%, taste 15%, time/effort 10%. These are tunable assumptions. Disable/reweight unavailable components; do not turn missing values into perfect scores. The “use existing” mode gives a stronger penalty to missing ingredients than shopping mode. Evaluate rather than hard-code weights forever.

Macro fit uses the caller’s logged intake and optional meal-level budget, not the whole daily remaining goal as an automatic dinner prescription. “Not logged” differs from “zero eaten.” Nutrition target satisfaction remains a ranking preference unless user sets an explicit bounded filter.

### Model roles and decision gates

| Task | MVP approach | Candidate AI / limitation |
| --- | --- | --- |
| Dietary/permission/stock checks | Deterministic code and reviewed metadata | Never delegated to probabilistic model |
| Exact nutrients and amounts | Nutrition/units engine | Never LLM arithmetic as source of truth |
| Recipe ranking | Deterministic baseline | Jev or a compact LLM optional; benchmark quality and latency |
| Explain suggestions | Fact template first | Hosted OpenAI/other LLM may paraphrase allowed facts; validate claims |
| Receipt OCR/mapping, Cycle 2 | Extraction → normalized candidates → human confirmation | Vision-capable hosted model or OCR; confidence and ambiguity shown |
| Substitutions, Cycle 2 | Reviewed substitution rules | Model proposes only eligible reviewed alternatives; recalculate/validate |
| Moderation, Cycle 3 | Policy rules and human queue | Model assists triage; appeals/uncertainty need staff |
| Proprietary ranking, Cycle 5 | Learn from consented exposures and outcomes | Gradient-boosted or embedding ranker before expensive LLM fine-tuning |

Jev is a real TypeSafe decision model that returns typed decisions/probabilities rather than recipe prose [S10]. It can be trialed for eligible-candidate ranking or categorization. Schema/type guarantees do not prove the decision is correct. Published vendor speed/cost claims are not an application SLA. Measure end-to-end behavior including request size, network, rate limits and fallback. Do not assume Jev directly interprets receipt photos without verified model support.

Qwen models can be served with tools such as vLLM, which exposes compatible API interfaces [S22]. Evaluate the exact model’s license, capabilities, hardware footprint and schema compliance. A supported API shape is not identical behavior. For 2–4 developers, hosted models are the initial recommendation; self-host only when residency, economics or task quality justify operating GPUs. Do not install every provider at launch.

### Typed provider boundaries

Internal interfaces: `Ranker.rank(eligible_candidates, safe_features)`, `Explainer.explain(facts)`, later `ReceiptExtractor.extract(asset)`. Restrict outputs to supplied candidate IDs and validated schemas. Version model ID, prompt/template, ranking policy and evaluation dataset. Use bounded retries, circuit breakers, timeouts, per-user quota and a kill switch. No agentic autonomous tools or unbounded planning loop are needed for this consumer app.

Cache deterministic results by household/caller, pantry revision, target revision, constraints, meal context and catalog version. Cache scope includes private ownership and expires on changes. Never share a private explanation across households. Optional text must not delay rendering recipes beyond the specified deadline.

### Data collection and proprietary learning

Log actual impressions, rank, preference actions, chosen recipe and confirmed cooking; tie outcomes to eligible catalog versions. A swipe skip is weak/contextual, save is intent, cooking is stronger behavior, and intake is a separate sensitive signal. Avoid training on private intake by default.

Separate permission for personal recommendations, product analytics and model training. Track contributor consent, content license, dataset version and example lineage. Avoid receipt raw images/text in training unless rights, data minimization and explicit permission support it. Aggregate where possible. Support withdrawal and future dataset exclusion; document limitations for already-trained weights and whether retraining is required. Consent alone does not cure missing third-party content rights.

Split evaluation by household and time to reduce leakage. Compare deterministic, Jev, hosted generative and optional Qwen approaches using top-k usefulness, choice/cook rate, latency, cost, calibration and restriction violations. Randomized A/B exposure requires consent/appropriate review; retrospective feedback has position/selection bias. Record exposure and experiment assignment before claiming uplift.

## 14. Security, privacy and compliance requirements

These are engineering controls and review requirements, not a conclusion that a particular law applies to every future jurisdiction. Canada-first commercial handling requires a privacy assessment of applicable federal/provincial rules; Quebec and additional countries may change requirements. Obtain suitable professional review before expanding geography.

Canadian OPC guidance emphasizes meaningful consent, appropriate purposes and explicit consent for sensitive/unexpected uses [S11]. Treat nutrition goals, diary and household composition as sensitive design inputs. No sale of dietary data, advertising profiling from food logs or default training permission.

| Threat / failure | Required control |
| --- | --- |
| Cross-household or diary ID access | Backend ownership checks, private-schema DB roles, RLS defense, negative authorization tests |
| Leaked keys | Server-only provider keys; secret manager; no secrets in prompts, repo, mobile bundle or logs |
| Account takeover/invite abuse | Managed auth, reauthentication for sensitive actions, expiring hashed invites, throttling, staff MFA |
| Concurrent/double stock deduction | Stable row locks, version checks, idempotency and atomic movements |
| Receipt/photo personal data | Private storage, size/type limits, metadata stripping, scanning and short retention |
| Prompt injection in imported content | Treat as data; no model credentials/tools; schema constraints and deterministic validation |
| Untrusted URL imports, later | Allowlist/SSRF controls; no general server fetch capability in MVP |
| Unsafe recommendations | Reviewed ingredient/allergen metadata, fail-closed hard constraints, no medical or food-safety guarantees |
| Staff abuse | Least-privilege roles, audited access and user-approved support diagnostics |
| Sensitive analytics | No food diary/receipt payloads in analytics or session replay; redact traces and disable replay on sensitive screens |
| Supply-chain compromise | Locked dependencies, vulnerability/secret scanning, artifact provenance and dependency review |

### Data lifecycle defaults

**ARCHITECT ASSUMPTION:** receipts, introduced later, deleted within 30 days after review unless user explicitly keeps them; structured reviewed purchases retained for inventory/history. Pending uploads expire after 24 hours. Operational logs default 30 days, security audit records 180 days subject to justified review. Raw AI inputs are not retained by default; store minimal redacted reproducibility metadata. Review provider retention settings and contractual training usage individually.

Account deletion: stop access, revoke sessions/invites/device tokens, process personal table/media deletion, redact retained shared attribution, notify processors and expire exports. Proposed operational target: primary-system deletion within 30 days with status shown to user; validate any applicable legal response deadlines. Backup retention and restoration procedures must prevent reintroducing deleted data. Publish actual retention periods and exceptions rather than claiming instantaneous erasure from every backup.

Export: user-private diary/preferences plus authorized household data, in machine-readable format with short-lived authenticated retrieval. Public account-deletion/support web pages are necessary even though the consumer app is native [S7].

Apple’s review rules affect login, account deletion, digital subscriptions and later UGC moderation [S6]. Google Play requires accurate data safety and account deletion disclosures and a health-app declaration reflecting nutrition features [S7, S12]. Re-check current policies at submission; completing a form does not prove compliance. For subscriptions later, validate required native store billing by storefront/product rather than assuming a universal Stripe route. Grocery physical goods use a separately reviewed payment/merchant flow.

## 15. Performance, availability and scaling

All targets are **proposed SLOs to validate** in release-like conditions, not vendor guarantees. Test both app platforms, representative midrange phones and Canadian network paths.

| Area | Initial target / interpretation |
| --- | --- |
| Warm API reads | p95 under 500 ms server-side at pilot load, excluding media/network |
| First recommendation set | p95 under 2 s from request to usable deterministic cards on tested network |
| Optional AI explanation | Deadline 3 s; template fallback, never block cards |
| Stock/cook confirmation | p95 under 1 s server-side without external calls |
| Cold app start | Usable cached shell under 3 s on selected baseline devices |
| Core API monthly availability | Target 99.5% for MVP; measure and define maintenance policy |
| Crash-free sessions | At least 99.5% in beta before broad release |
| Household stock refresh | Foreground polling/invalidation normally reflects changes within 15 s; confirmations always revalidate immediately |
| Database recovery | Proposed RPO 1 hour / RTO 4 hours, contingent on configured and tested backup/PITR capabilities |

Initial load scenario: 10,000 registered users; 1,000 DAU; 3 recommendation sets/user/day = 3,000/day. Each returns 5 cards; this is not 15,000 model calls. Benchmark 100 concurrently active clients and 30 requests/second for 15 minutes, with household write hot spots; revise from observed traffic. Auth-provider and storage limits are part of capacity testing.

Scale progressively: query/index tuning → connection-pool limits/cache → horizontally scaled API/workers → dedicated queue/search/analytics if observed bottlenecks justify it. Consider read replicas only after measured read demand; pantry writes always use the authoritative primary. Partition large event tables based on size/maintenance evidence. Separate recommendation inference into a service only when release/scaling independence is worth the operational cost.

## 16. Offline, localization and notifications

MVP offline: cache only rights-permitted catalog recipes, saved selection summaries and limited nonsensitive app state. Avoid persistent diary/pantry caches unless they are encrypted and deletion/logout flows are tested. Authentication tokens go in SecureStore; ordinary SQLite is not assumed encrypted. Expo documents available secure storage and SQLCipher options [S20].

Disable inventory mutations offline with a clear reconnect message; allow a local unsent personal note only if distinguished from a recorded intake entry. Full offline writes require a later operation queue, client IDs, conflict semantics and revalidation; they must not be added as generic optimistic mutations.

Store text outside component code; locale-specific labels, unit conversions and date/time formatting. Canadian English launch does not guarantee French/Quebec readiness. Country, locale, units, currency and timezone are independent fields. Preserve local date for consumed entries through travel and daylight-saving transitions; user can explicitly move an entry to another day.

Use local notification timers where possible. Server push reminders require device opt-in, channel preferences, quiet hours, deduplicated sends and stale token cleanup. Notification delivery is best effort. A lock-screen message can say “Your cooking reminder” rather than expose calorie goals. Email invites/verification are transactional; marketing communication has separate consent and unsubscribe requirements.

## 17. QA and testing architecture

Test the domain against real PostgreSQL, not SQLite substitutes for RLS/locking/constraint behavior. Routine UI layout changes do not need exhaustive new tests; safety, permissions, quantities and shared mutations require meaningful coverage.

| Layer | Tools / scope | Release evidence |
| --- | --- | --- |
| Domain unit/property tests | pytest/Hypothesis for units, scaling, nutrients, inventory and date arithmetic | Deterministic fixtures, no missing nutrient becoming zero, no negative stock |
| API/DB integration | Real Postgres with production-style roles, managed auth/token test fixtures | Household/user isolation, transaction rollback and retry behavior |
| Contract tests | OpenAPI schema diff and generated TypeScript client compilation | Client/server agreement and documented breaking changes |
| Mobile component tests | React Native Testing Library plus chosen compatible runner | Chooser actions, confirmation, unavailable quantities and accessibility labels |
| Native E2E | Maestro iOS/Android test builds [S9] | Sign-in, pantry, cooking, private portion, deletion paths |
| AI evaluation | Frozen synthetic/rights-cleared household cases and blinded human review | Candidate validity, truthful explanations, calibrated decisions and fallback |
| Performance/reliability | k6 or Locust; provider fault injection; worker lease/retry tests | SLO report, cost-per-workflow, concurrency and dependency failures |
| Device/accessibility | Real iPhone/Android, screen readers, large text, reduced motion, permissions denied | Manual signoff beyond emulator-only testing |
| Security/ops | Dependency/secret scans, authorization probes, restore rehearsal | No known unresolved critical vulnerabilities; functional recovery and purge |

### Critical test matrix

| Test ID | Requirement | Scenario and expected result |
| --- | --- | --- |
| T01 | FR-01/02 | Household B guesses A's stock/cook IDs → no read/write; same-household member cannot read A's diary |
| T02 | FR-03/05 | Ingredient exists with unknown quantity → no “all ingredients sufficient” claim |
| T03 | FR-04/09 | Target effective date changes → old intake snapshots and historical target context remain reproducible |
| T04 | FR-05 | Excluded sesame alias/tahini compound or unknown allergy mapping → candidate excluded from compatibility recommendations |
| T05 | FR-06 | Skip today versus Dislike versus undo → distinct effective signals and retained exposure history |
| T06 | FR-07/09 | Raw/cooked rice mismatch, drained chickpeas and ingredient-specific density → verified mapping or explicit unknown; no silent conversion |
| T07 | FR-08 | Two requests consume last 200 g; two retries of same cook → one valid deduction, no negative stock, same retry response |
| T08 | FR-08/09 | Cook 4 portions, eat 1 now and 1 later → one raw deduction; two private intake events; no automatic logs for other members |
| T09 | FR-09 | Snack/manual food log → private totals update, household pantry unchanged |
| T10 | FR-08 | Network loss after commit then retry → existing event returned, no duplicate batch/outbox |
| T11 | FR-05 | AI timeout, rate limit, invalid IDs or invented nutrient explanation → validated deterministic results/template |
| T12 | FR-01/11 | Delete account then restore a backup → deletion ledger reapplied; sessions/media inaccessible |
| T13 | FR-02 | Membership removed while stock confirmation begins → stale membership cannot authorize a new committed mutation |
| T14 | FR-09/11 | DST, timezone travel, offline screen and denied notifications → clear local-day totals and intact core flow |
| T15 | FR-12 | Content license expires or recipe withdrawn → no new recommendations; retention/display follows its rights policy |
| T16 | FR-06/11 | Screen reader without swipe, large text, reduced motion → all chooser and confirmation actions possible |
| T17 | Cycle 2 | Duplicate blurry receipt with ambiguous SKU → one reviewed import; no automatic inventory change |

For T04, metadata quality matters as much as code: catalog review must identify compound ingredients and aliases. No automated test establishes real-world absence of cross-contact.

### AI benchmark and go/no-go

Prepare about 300 synthetic or explicitly consented cases covering empty/sparse pantry, restrictive diets, unknown quantities, conflicting household needs, unavailable nutrition and repeated skips. Separate tuning/evaluation sets. Measure deterministic baseline, optional Jev ranker, hosted LLM and optionally Qwen on the same candidates.

Proposed gates: zero prohibited candidate IDs or hard-filter bypasses; at least 99% factual explanation consistency on the fixture set after validation/fallback; p95 latency within the workflow target; human review finds an actionable recipe in at least 70% of feasible cases. Zero observed violations on a finite test set is a release criterion, not proof of universal safety. Require statistically credible benefit before replacing the deterministic ranker; otherwise ship the simpler baseline.

## 18. Deployment, operations and application lifecycle

### Environments and infrastructure

Separate local/dev, staging and production identities, databases, storage, keys and push configuration. Staging uses synthetic data. No production diary/receipt export into developers' laptops or agent context.

Suggested deployment: EAS for native builds; a managed container platform for API/worker; Supabase Canadian primary region. Azure Container Apps is a candidate fitting a Python/container team; confirm region, minimum replicas, worker behavior, network path and data-residency settings before provisioning [S23]. AWS ECS/Fargate in Canada is an alternative after comparable operational evaluation. Use one cloud plan, not multiple redundant platforms for MVP.

Keep at least one API replica warm where required by measured latency; worker runs with leases and bounded concurrency. Infrastructure as code defines network access, secret references, alarms, DB plan and backup configuration. Configure paid backup/PITR features necessary for the chosen RPO; managed “backup” alone is not a tested recovery capability.

### CI/CD flow

PR: lint/type checks → domain/API tests → OpenAPI client generation/diff → dependency/secret scans → staging build/smoke. Main: immutable container build → additive migration → staging deploy → native smoke/integration → approved production rollout → health/SLO monitoring. Keep app-store release approvals separate from backend rollouts.

Native EAS builds use staging/production bundle identifiers, signing credentials and release channels. Run device tests on release-like builds, not only Expo Go. EAS Update is limited to compatible runtimes; native dependency/permission changes need an appropriate new binary and store process [S15]. Do not assume over-the-air updates can deliver arbitrary functionality outside store rules.

### Versioning and rollback

Support at least the current and immediately preceding app API contract through an agreed grace period; old store-installed clients may remain for weeks. Prefer expand/backfill/contract database changes. Never destructively drop a used field in the same deploy that introduces a replacement. Version catalog/nutrition policies independently from application code.

Rollback containers/compatible JS updates and disable AI/receipt/publishing independently with kill switches. Database corrections require reviewed forward migrations; restoring a backup is not an ordinary app rollback. Communicate degraded functionality in app when appropriate.

### Operations and support

Dashboards: request latency/errors, DB pool saturation, job backlog/retries, auth failures, crashes, model costs/fallbacks, content mapping failures and account deletion SLA. Traces use request IDs and redacted metadata. Alerts have an owner and runbook, not only an email address.

Runbooks: AI outage, auth outage, stock inconsistency, recipe safety complaint, leaked key, failed notifications, stuck deletion, DB restore and compromised staff account. User support has an in-app issue form and published contact address. Document business-hours support for pilot; do not promise continuous incident response without staffing it.

Lifecycle: discovery → prototype → technical spikes → incremental build → private beta → store submission → monitored release → quarterly privacy/content/security review → measured new cycles → deprecation with notice/export → deletion/archival per policy. Budget for dependency upgrades, expired recipe rights, food database refreshes and native store policy changes.

## 19. Cost model and business model

No live vendor quote is implied. The figures below are **hypothetical USD planning allowances**, excluding engineering salaries, tax, app-store fees, content/nutrition review, legal work and moderation. Obtain current regional plan quotes before committing. CAD default in the product does not change this technical-cost currency.

| Component | Small beta allowance/month | Primary driver |
| --- | --- | --- |
| Managed DB/auth/storage/backups | $75–250 | Compute, backup/PITR plan, stored assets and egress |
| API/worker and admin hosting | $75–250 | Warm replicas, worker activity and logs |
| Monitoring/build/email/push operations | $50–200 | Sessions, logs, native builds and email |
| AI contingency | $50–300 | Requests, input size, explanations and later receipt images |
| Total modeled allowance | $250–1,000 | Scenario budget, not researched price commitment |

Transparent AI sensitivity: 1,000 DAU × 3 sets/day × 30 days = 90,000 sets/month. If 30% use AI and the assumed cost is $0.002–$0.01 per request, one-call requests cost $54–$270/month. If every set uses AI, $180–$900/month. Three calls per set triple the relevant total. These are arbitrary unit-cost assumptions for sensitivity analysis; they are not Jev/OpenAI/Qwen price claims. Receipt processing adds independent image/OCR cost.

Proposed business model: free core discovery and basic logging, later paid household automation/weekly plans/advanced history. Test willingness to pay and whether users need only one paid household entitlement. No amount is set here. Ads based on nutrition data are excluded. Affiliate grocery links later need disclosure and must not distort recommendation usefulness. Measure gross margin per active household before operating an owned checkout or expensive hosted model.

## 20. AI coding agent repository and workflow

Use official OpenAI documentation for Codex instruction discovery [S13], Claude Code documentation for CLAUDE.md/import behavior [S14] and GitHub documentation for Copilot custom instruction files [S24]. The following conventions are project recommendations, not default behavior guarantees across every agent/version.

### Proposed repository map

| Path | Purpose |
| --- | --- |
| `apps/mobile/` | Expo app, component tests and native configurations |
| `apps/admin/` | Staff/admin and public support/privacy/deletion pages |
| `services/api/` | FastAPI routes, domain modules, persistence and model adapters |
| `services/worker/` | Thin worker entrypoint importing the same domain services |
| `packages/api-client/` | Generated TypeScript types/client from committed OpenAPI |
| `docs/requirements.md` | This baseline, stable requirement/test IDs |
| `docs/architecture/` | ADRs, schema/data ownership, security and deployment diagrams |
| `docs/plans/` | Feature implementation plans with acceptance criteria |
| `tests/e2e/` | Maestro workflows and synthetic fixtures |
| `tests/evals/` | Versioned rights-cleared model benchmark and result reports |
| `infra/` | Terraform/Bicep and environment configuration templates |
| `AGENTS.md` | Canonical concise project engineering instructions |
| `CLAUDE.md` | Claude-specific entrypoint importing canonical instructions |
| `.github/copilot-instructions.md` | Equivalent concise Copilot rules plus reference to canonical docs |

No application repo is created by this document. These paths/commands are setup requirements to implement during bootstrap, not claims that files or tests already exist.

### Suggested canonical AGENTS.md content

```text
Product: household pantry + private calorie/macro logging.
Read docs/requirements.md and the relevant ADR before changing a domain.
Use requirement IDs and acceptance criteria in plans and PR descriptions.
Preserve private user scope and shared household scope separately.
Never infer eating from cooking or pantry quantity from a receipt.
Never let AI override restrictions, permissions, nutrition math or stock locks.
Use Decimal quantities, reviewed conversions and versioned nutrition snapshots.
All shared stock mutations require authorization, idempotency and a DB transaction.
Generate the TypeScript client from OpenAPI; do not hand-edit generated types.
Use synthetic fixtures; never put real food diaries, receipts or secrets in context.
Add meaningful tests for authorization, inventory, nutrient and API behavior changes.
Run the documented checks relevant to the touched module and report actual results.
Do not claim a test passed if it did not run.
Keep changes within the specified release cycle and avoid speculative infrastructure.
Flag destructive migrations, new data uses, content-rights changes and production
deployment to the accountable human owner under the repository release policy.
```

Claude entrypoint example:

```text
@AGENTS.md
Use the matching docs/plans/ feature plan. Report requirement coverage and checks.
```

Use only short canonical rules in each tool’s entrypoint; do not assume every tool follows imports or AGENTS.md identically. Confirm active instructions in each tool during onboarding. Agent permissions are scoped to development environments, branches and approved repositories. Production credentials and unrestricted data access remain outside agent defaults.

### Bootstrap commands to define, then verify

Standardize a root task runner with `make setup`, `make lint`, `make typecheck`, `make test-api`, `make test-mobile`, `make generate-client`, `make test-e2e`, `make eval-recommendations`, `make dev`, and `make verify`. Wire each to the chosen package scripts and Python environment. Provide macOS/iOS and Linux/Android notes; native iOS build/test capability requires suitable Apple tooling or managed CI.

Use pinned Node/Python/runtime versions, pnpm/uv lockfiles where selected, `.env.example` with placeholders and a synthetic seed command. A bootstrap PR must demonstrate the documented commands work before later tasks depend on them.

### Agent task template

```text
Implement FR-08 cooking confirmation for MVP only.
Read the inventory ADR, database schema and acceptance tests T07/T08/T10/T13.
Plan the API contract and transaction boundary before changing code.
Include actual ingredient/yield review, stock version conflicts and idempotency.
Do not create intake entries automatically and do not call an LLM in a DB lock.
Add real-Postgres concurrency and retry tests; update generated OpenAPI client.
Report changed behavior, checks actually run and remaining release limitations.
```

A human owns acceptance and merges. Keep one agent/task/branch ownership convention when the team uses multiple agents; avoid simultaneous edits to the same migration sequence or generated contract. Use separate worktrees and agreed interfaces if the team delegates in parallel. An agent review can assist, but cannot replace human nutrition/content, privacy or deployment accountability.

## 21. Implementation backlog and traceability

| Epic | Requirement scope | Owner pattern | Dependencies / completion evidence |
| --- | --- | --- | --- |
| E01 Bootstrap and contracts | Repo, CI, synthetic fixtures, OpenAPI client | Staff/backend + mobile developer | Verified setup commands and environments |
| E02 Identity and households | FR-01/02 | Backend + mobile | E01; native login, invite, isolation tests |
| E03 Food/catalog/content | FR-07/12, nutrition sources/rights | Backend + editor/reviewer | E01; reviewed mappings and publish gate |
| E04 Pantry | FR-03 | Backend + mobile | E02/03; canonical search, unknown quantity, locking tests |
| E05 Chooser/ranking | FR-04/05/06 | Mobile + backend | E03/04; baseline, feedback and accessibility tests |
| E06 Cooking and intake | FR-08/09 | Backend + mobile | E02–05; portion math and concurrent stock tests |
| E07 Settings/privacy/history | FR-10/11 | Full-stack + QA | E02/06; cache purge, exports/deletion, date semantics |
| E08 Operations/admin | FR-12, SLOs, deployment | DevOps-capable developer | E01/03; staff MFA, alerts and recovery drill |
| E09 Hardening/beta | All MUST and critical tests | Team + independent reviewers | E02–08; device and store release evidence |

For a 2-developer team: one backend/domain lead, one mobile lead, both share operations/admin; obtain fractional design, QA and nutrition/content review. For 4 developers: backend/domain, mobile/UX, catalog/admin, and infrastructure/quality contributions with shared code review. “2–4 developers” does not remove the need for editorial and nutrition expertise.

Definition of done per epic: agreed behavior and edge cases, versioned API/schema, relevant meaningful tests, documentation/ADR, observability and recovery path, no new unapproved data purpose, and demonstrable staging workflow. All release criteria must map to tests or named manual review evidence.

## 22. Risk register and decision records

| Risk | Mitigation / trigger for reconsideration |
| --- | --- |
| Inventory upkeep causes abandonment | Presence-first capture, usage confirmation, diary study; narrow stock accuracy promise if maintenance remains high |
| Calorie tracking doubles product complexity | Minimal manual targets, simple external food entry and reusable batch portions; validate logging adoption before full tracker parity |
| Catalog cannot serve diverse households | Track no-match cases; deliberately curate cuisine/diet/time coverage; expand content before AI invention |
| Nutrition inaccuracies | Reviewed mappings, raw/cooked states, documented conversions and honest unknown values |
| Recipe/photo rights block offline/training | Owned/licensed content, explicit permission flags and removal propagation |
| Shared household privacy leakage | Distinct user/household scopes, tenant tests and permission review |
| New model produces confident wrong decisions | Deterministic policy boundary, held-out evals, typed candidate limits and kill switch |
| Public community needs more staffing than expected | Gate Cycle 3 on moderation coverage and abuse controls; private pilot first |
| Grocery integrations unavailable | Never depend on account linking for usefulness; confirm partner API terms before committing |
| Budget rises with AI/media | Per-task quotas, caching, cost dashboard and model-use sensitivity analysis |
| Mobile app updates lag backend | Compatible API window, additive schema changes, minimum version messaging where necessary |
| Global launch changes obligations | Country-by-country privacy/store review and localization gates |

Required ADRs before implementation: shared versus private ownership; Expo framework choice; backend language; catalog rights strategy; nutrition representation/conversion policy; RLS and backend DB-role design; inventory locking/idempotency; model routing/evaluation; data retention/consent; deployment/backup selection. ADRs include alternatives, chosen behavior and a revisit trigger.

## 23. MVP release checklist

- All MUST requirements are demonstrated on iPhone and Android release-like builds.
- Owned/licensed recipes and images have review and provenance records; no prohibited cache/training assumptions.
- Pantry unknown quantities and private personal nutrition are represented correctly.
- Concurrent cooking/retry/undo behavior passes real-Postgres tests.
- Daily nutrition derives from actual logged intake; other-food logging works; planned food is separate.
- Hard exclusion metadata reviewed and deterministic; no model bypass or unsupported allergy certification.
- Guest demo, online failure, offline reading and notification denial states are usable.
- Native login, profile linking and account deletion work; privacy/support web pages are live.
- Staff roles, MFA, audit and support access operate as designed.
- Dependency/secret scans have no unresolved release-blocking findings.
- Load/AI evaluation reports meet agreed targets or deviations have explicit product acceptance.
- Backup restore and post-restore deletion replay work.
- Store privacy/data-safety/health declarations match actual SDK and processor behavior.
- Pilot measurement plan distinguishes engagement from verified savings/waste reduction.
- Named humans own content quality, operational incidents and release decisions.

## 24. Research references

Research accessed 6 October 2026. URLs are primary vendor, government or standards sources. Framework capability evidence does not constitute a performance guarantee or grant all necessary rights. Architecture, targets and roadmap estimates are original recommendations. Recheck mutable terms, prices and store policies at implementation/submission.

| ID | Primary reference | Used for |
| --- | --- | --- |
| S1 | [Expo documentation](https://docs.expo.dev/) | Native shared framework/build ecosystem |
| S2 | [Supabase row-level security](https://supabase.com/docs/guides/database/postgres/row-level-security) | Database authorization mechanisms |
| S3 | [FastAPI features](https://fastapi.tiangolo.com/features/) | OpenAPI/validation capabilities |
| S4 | [USDA FoodData Central API guide](https://fdc.nal.usda.gov/api-guide/) | Nutrition API, public-domain/CC0 terms |
| S5 | [Spoonacular API terms](https://spoonacular.com/food-api/terms) | Storage, competing use, attribution and derived-data limits |
| S6 | [Apple App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) | Login, deletion, UGC, subscription review requirements |
| S7 | [Google Play account deletion](https://support.google.com/googleplay/android-developer/answer/13327111) | In-app and web deletion paths |
| S8 | [W3C WCAG 2.2](https://www.w3.org/TR/WCAG22/) | Accessibility, alternatives to dragging and web criteria |
| S9 | [Maestro React Native support](https://docs.maestro.dev/get-started/supported-platform/react-native) | Native testing option |
| S10 | [TypeSafe Jev introduction](https://typesafe.ai/blog/introducing-system-one-models-and-jev) | Typed-decision model role; vendor claims must be benchmarked |
| S11 | [Canadian OPC consent guidance](https://www.priv.gc.ca/en/privacy-topics/privacy-laws-in-canada/the-personal-information-protection-and-electronic-documents-act-pipeda/p_principle/principles/p_consent/) | Meaningful consent and sensitive/secondary uses |
| S12 | [Google Play health declaration](https://support.google.com/googleplay/android-developer/answer/14738291) | Nutrition/health declaration review |
| S13 | [Official AGENTS.md guidance](https://learn.chatgpt.com/docs/agent-configuration/agents-md) | Codex project instruction discovery |
| S14 | [Claude Code memory](https://code.claude.com/docs/en/memory) | CLAUDE.md and explicit imports |
| S15 | [Expo runtime versions](https://docs.expo.dev/eas-update/runtime-versions/) | Compatible updates and native build boundaries |
| S16 | [TanStack Query documentation](https://tanstack.com/query/latest/docs/framework/react) | Server-state caching/synchronization option |
| S17 | [SuperCook](https://www.supercook.com/) | Existing ingredient-based discovery |
| S18 | [Samsung Food+](https://samsungfood.com/food-plus/) | Existing pantry/planning/nutrition overlap |
| S19 | [MyFitnessPal](https://www.myfitnesspal.com/) | Existing calorie/macro tracking |
| S20 | [Expo data storage](https://docs.expo.dev/develop/user-interface/store-data/) and [SQLite](https://docs.expo.dev/versions/latest/sdk/sqlite/) | SecureStore/cache/encryption options |
| S21 | [Supabase regions](https://supabase.com/docs/guides/platform/regions) | Canadian primary-region option |
| S22 | [Qwen deployment guide](https://qwen.readthedocs.io/en/stable/getting_started/quickstart.html) and [vLLM compatible server](https://docs.vllm.ai/en/latest/serving/openai_compatible_server/) | Candidate self-hosted deployment; exact-model review still required |
| S23 | [Azure Container Apps overview](https://learn.microsoft.com/azure/container-apps/express-overview) | Container deployment candidate and region verification |
| S24 | [GitHub repository instructions](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/add-custom-instructions/add-repository-instructions) | Copilot instruction entrypoint |


---

# Appendices (from CookCircle — Scaling Gaps & Dev Setup Guide, 7 Oct 2026)

Parts 1b–1d below extend this PRD: ADR-11–15, FR-13, tests T18–T52, epics E10–E18.

## Appendix — Part 1b — What to add to the PRD before v0.2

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

## Appendix — Part 1c — Gap resolutions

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

## Appendix — Part 1d — Fetching and displaying nutrition data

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


---

# Appendix — Part 2 — Social Circle (Cycle 3, added 2026-12-21)

Owner-approved product direction from the working session of 21 December 2026 (decisions D-242 to D-247). It extends Cycle 3 (Community) and reuses E12–E15 and E18. Every rule in FR-13, Gap 13 (diet safety) and the constitution still applies.

## Vision

**CookCircle is where home cooking becomes social.** Strava turned a solitary run into something you share with friends. CookCircle does the same for the meal you cooked tonight, the potluck you're organising this weekend and the supper club running from a neighbour's kitchen.

What sets it apart from Instagram and other recipe apps:

1. **It knows your kitchen.** The feed ranks recipes by your taste *and* by what is in your pantry, so "that looks good" becomes "I can cook that tonight".
2. **It gets people to the table.** Posts lead to cooking, and cooking leads to gatherings. Instagram ends at a like; CookCircle ends with people at a meal.
3. **It works for everyone.** One Share button, one question per step and plain language, so a grandparent and a student can both use it without help.

### North-star metric and growth loops

- **North star:** *shared meals per weekly active user*, counting cooks shared, gatherings held and pop-up seats filled. Proposed target, to validate in the pilot.
- **Loop 1, gatherings:** a host invites guests by private link, guests sign up to RSVP, and guests later host their own gatherings. Every gathering brings in new users.
- **Loop 2, reels to cooking:** a user imports a reel, it becomes a recipe card, they cook it from their pantry, they post "Made it", and friends save the recipe.
- **Loop 3, circles:** a circle's shared feed and events bring members back every week. Each circle is a small, close community.
- **Guardrails:** no calorie or weight leaderboards, no guilt streaks, no engagement-bait notifications. Social pushes stay within the gap 18 cap of 5 per day.

## FR-14 — Share flow and audience — MUST (Cycle 3)

One prominent **Share** button opens four plainly labelled choices: **Snap what I made** (photo plus caption, as on Instagram), **What I'm cooking** (tonight or this week), **Plan a gathering** and **Import a reel**.

- **What I'm cooking:** the app may *suggest* a card from the household's meal plan or today's pick. Nothing is shared until the user reviews it, can edit or remove any item, and taps Share. The user can also pick or type dishes manually. A plan post never means the meal was cooked or eaten (constitution I).
- **Audience picker on every post:** *Circle* (pick one), *Friends* (approved followers) or *Public*. **Friends is pre-selected.** Public is never pre-selected. Each option shows a one-line explanation. A preview always appears before posting.
- **Plain-language steps:** each screen asks one question ("Who should see this?"). Buttons have word labels, not only icons. Every swipe has a button alternative (constitution VIII).
- No intake, targets, pantry quantities or household name appear in any post (T36 still applies).

Acceptance: T53, T54, T55.

## FR-15 — Circles — MUST (Cycle 3)

Private, invite-only groups such as "Sunday Potluck Crew" or "Office Lunch Club", each with its own feed, members and gatherings.

- Roles are owner, admin and member. Members are invited from Friends or by a single-use, expiring link that requires sign-up. Size is capped at 150 (a proposal).
- Circle posts are visible only to current members. Leaving or being removed revokes access straight away. Report, block and mute work inside circles. A block hides each person's content from the other inside a shared circle.
- Circle names and descriptions pass the moderation watch list. No public directory of circles exists in this cycle.

Acceptance: T56, T57.

## FR-16 — Gatherings: potlucks, lunches and dinners — MUST (Cycle 3)

- A host creates a gathering with a title, date and time, place and an optional guest limit. Guests come from Friends, a circle or a private link.
- **RSVP:** Going, Maybe or Can't go, plus a waitlist when full.
- **Who brings what:** the host lists dish slots (main, side, dessert, drinks). Guests claim a slot and can attach a recipe. Guests can also share dietary restrictions *with the host only*, as an explicit opt-in per gathering. These never come from private targets.
- **Place privacy:** before acceptance, guests see the neighbourhood only. The exact address is shown only to accepted guests and is removed 7 days after the gathering.
- **Event chat:** each gathering has a group thread that reuses E18 chat, with its safety controls and switches.

Acceptance: T58, T59.

## FR-17 — Home pop-ups and supper clubs — SHOULD (Cycle 3)

A gathering of type *pop-up* lets home cooks run small dinners, nooks or speakeasy-style supper clubs from their home.

- **No money moves in the app in this cycle.** A host may show a suggested contribution as text. Paid ticketing needs a later decision covering the payments partner, refunds and permits.
- **Public "near me" list:** hosts choose invite-only (the default) or public for each pop-up. Public listing requires a staff-verified host, an attestation that the host follows local food and home-business rules, and an allergen and ingredients note. The list shows neighbourhood-level location only (a coarse area, never coordinates). Guests *request* a seat, and the host approves. The exact address is released only after approval.
- Guests can report a pop-up. Repeated reports or safety reports pause the listing until reviewed. CookCircle does not certify food safety and the app says so.

Acceptance: T60, T61.

## FR-18 — Discovery feed (reel-style) — MUST (Cycle 3)

- A full-screen, vertical, swipe-up feed of photo posts, recipe cards and imported reel links. Every swipe has Next and Previous buttons.
- **Ranking** reuses the deterministic recommendation pipeline. Exclusions and allergies are filtered in code first (constitution IV). The order then reflects taste, pantry match ("You have 6 of 8 ingredients") and social closeness. Affiliate signals are never a ranking feature (D-081). There is no sort by calories.
- **Video upload is out of scope** until a video moderation pipeline exists. Imported reels appear as a link card.

Acceptance: T62.

## FR-19 — Instagram reel import — SHOULD (Cycle 3)

- The user shares a reel link into CookCircle (share sheet) or pastes it. CookCircle stores **only the URL and the text the user types or pastes**: caption, ingredients and steps. **It never downloads, rehosts or scrapes the video.**
- Ingredient lines go through the existing UGC parser (gap 10 rules: confidence below 0.8 needs confirmation, and unmapped lines mean incomplete nutrition).
- The result is a **private recipe card** in My recipes, credited to the source with "Original reel by @handle" and the link. Sharing posts the link and the user's own notes, never a copy of the creator's content.
- Metadata such as creator name, title and thumbnail comes from Meta's official oEmbed endpoint *only* if an approved app token is configured. It is shown under Meta's display terms, not stored beyond them, and the feature degrades cleanly without it (constitution XI).

Acceptance: T63, T64.

## Usability for every age

- At least 48 pt tap targets and high contrast app-wide. Text scales to the largest system size without clipping.
- Before the Cycle 3 gate: a usability test with at least 5 participants aged 60 or over and at least 5 aged 18–25. Each must complete *Share a photo*, *Join a circle* and *RSVP to a gathering* without help.

## Tests

- T53: a "What I'm cooking" suggestion is never visible to anyone until the author confirms it; removed items never appear.
- T54: every post creation defaults to Friends; a post to a circle is unreadable by non-members (API and RLS).
- T55: no post, circle, gathering or pop-up payload contains intake, targets, pantry quantities or household name.
- T56: leaving or removal from a circle revokes feed, post and gathering access immediately.
- T57: circle invite links are single-use, expire, and cannot be redeemed by a blocked user.
- T58: the exact address is returned only to accepted guests and is purged 7 days after the gathering.
- T59: guest dietary notes are visible to the host only and only for that gathering.
- T60: a public pop-up listing never exposes coordinates or exact address; unverified hosts cannot list publicly.
- T61: report thresholds pause a public pop-up until staff review.
- T62: the discovery feed never returns an item that violates the viewer's exclusions; each swipe action has a button equivalent.
- T63: reel import stores no media bytes from Instagram; with no oEmbed token configured the import still works.
- T64: an imported recipe card is private by default and credits the original creator link.

## Out of scope for this part (parked)

- Paid pop-up tickets, video uploads, a public directory of circles, a map with pins
- Cheat or flex meals (parked by the owner on 21 December 2026)
- Snap-to-pantry photo recognition, store ordering (Sobeys, Walmart, Metro), price comparison and household budget: next PRD round, building on gap 21 and C2-H

## Gate

Part 2 features ship behind default-off switches (`social.circles.enabled`, `social.gatherings.enabled`, `social.popups.enabled`, `social.discovery.enabled`, `social.reel_import.enabled`). They turn on only after the revised Cycle 3 gate, a privacy review, counsel's review of FR-17 (home food rules, liability) and FR-19 (Meta platform terms), and the usability test above.
