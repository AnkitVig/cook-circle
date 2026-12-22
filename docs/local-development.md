# Running CookCircle locally

Everything runs on your Mac: Supabase (Postgres, auth, storage, email catcher) in Docker, the FastAPI API and worker, the Next.js admin/public site, and the Expo app in the iOS Simulator or Android emulator. No cloud account is needed. External services (AWS, Apple, Google, RevenueCat, Anthropic, PostHog, Sentry, CSAM scanning) are optional and switch themselves off until you add their keys (D-091).

## 1. One-time setup

Prerequisites from the setup guide (Part 2): Docker Desktop running, Node 24 (fnm), pnpm, uv, Xcode, JDK 17, Supabase CLI.

```bash
cd ~/Downloads/cookcircle
pnpm install
cd services/api && uv sync && cd ../..
supabase start                      # Postgres :54322, API :54321, Studio :54323, Mailpit :54324
```

Create `services/api/.env` (never committed; `make db-setup` reads it):

```bash
ENVIRONMENT=local
API_DB_PASSWORD=<any random string>
WORKER_DB_PASSWORD=<another random string>
DATABASE_URL=postgresql+asyncpg://cookcircle_api:<API_DB_PASSWORD>@127.0.0.1:54322/postgres
WORKER_DATABASE_URL=postgresql+asyncpg://cookcircle_worker:<WORKER_DB_PASSWORD>@127.0.0.1:54322/postgres
MIGRATION_DATABASE_URL=postgresql+asyncpg://postgres:postgres@127.0.0.1:54322/postgres
SUPABASE_URL=http://127.0.0.1:54321
SUPABASE_SECRET_KEY=<SECRET_KEY from `supabase status -o env`>   # local dev key only
SMTP_HOST=127.0.0.1
SMTP_PORT=54325                     # Mailpit: emails appear at http://127.0.0.1:54324
WEB_BASE_URL=http://127.0.0.1:3000
```

Then:

```bash
make db-setup                       # migrations + restricted API/worker logins
cd services/api
uv run python -m cookcircle_api.cli download-cnf          # Health Canada CNF 2015 (~5 MB)
uv run python -m cookcircle_api.cli seed --with-cnf var/data/cnf-fcen-csv-2015.zip --dev-approve-mappings
```

`--dev-approve-mappings` marks the proposed nutrition mappings reviewed so you see real numbers locally. It refuses to run outside local/test. Seeded recipes are labelled "draft, not yet reviewed" (D-100).

Mobile env, `apps/mobile/.env` (publishable values only):

```bash
EXPO_PUBLIC_API_URL=http://127.0.0.1:8000      # Android emulator: http://10.0.2.2:8000
EXPO_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321
EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY=<PUBLISHABLE_KEY from `supabase status -o env`>
```

Admin env, `apps/admin/.env.local`: copy `apps/admin/.env.local.example` and fill the same publishable key.

## 2. Every day

| What | Command | URL |
| --- | --- | --- |
| Supabase | `supabase start` | Studio http://127.0.0.1:54323, Mailpit http://127.0.0.1:54324 |
| API | `make api` | http://127.0.0.1:8000/docs |
| Worker | `make worker` | (logs only) |
| Admin + public site | `pnpm --filter admin dev` | http://127.0.0.1:3000 |
| Mobile | `pnpm --filter mobile start`, then `i` (iOS) or `a` (Android) | |

`make dev` starts Supabase, the API, the worker and Expo together.

Sign-in: choose **Continue with email**, enter any address, and read the 6-digit code in Mailpit. Apple and Google buttons appear once their credentials are configured (see section 4). **Continue without an account** keeps everything on the device (guest mode, D-093).

Native sign-in with Apple/Google needs a development build (`npx expo run:ios`), not Expo Go.

## 3. Staff admin

1. Sign in once at http://127.0.0.1:3000/admin/sign-in with your email code (this creates your profile).
2. Grant yourself a role (local only):
   ```bash
   docker exec supabase_db_cookcircle psql -U postgres -c \
     "insert into app.staff_roles (user_id, role) select id, 'admin' from auth.users where email = 'you@example.com'"
   ```
   Roles: `admin`, `editor`, `nutrition_reviewer`, `support`, `trust_safety`.
3. Sign in again and enrol TOTP at `/admin/mfa` (any authenticator app). Staff pages need two-factor (aal2).

## 4. Turning things on

**Kill switches** (admin → Switches, or `PUT /v1/admin/switches/{key}`). Later-cycle features ship off (D-090):

| Switch | Default | Gate |
| --- | --- | --- |
| `planning.enabled` | on | Cycle 2 |
| `receipts.import.enabled` | off | needs D-127 sign-off + Anthropic key |
| `barcode.lookup.enabled` | off | needs D-125 ODbL review + `OPEN_FOOD_FACTS_ENABLED=true` |
| `social.enabled`, `social.posting.enabled`, `ugc.recipes.enabled` | off | Cycle 3 gate (FR-13, moderation staffing) |
| `chat.enabled` | off | Cycle 4 |
| `chat.attachments.enabled` | off | chat photos; also needs a CSAM provider (D-210, D-240) |
| `billing.enabled` | off | Cycle 3/4 |
| `ml.ranker.enabled` / `ml.ranker.shadow` | off / on | Cycle 5 evidence gate |

**External services**: add to `services/api/.env`, or put one file per secret in a directory and set `COOKCIRCLE_SECRETS_DIR` (file names are the lower-case setting names, e.g. `anthropic_api_key`). The staff dashboard shows which integrations are configured.

| Service | Settings |
| --- | --- |
| Anthropic (explanations, receipts) | `ANTHROPIC_API_KEY` |
| Email (SES in production) | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_FROM` |
| Push | `EXPO_ACCESS_TOKEN` (optional) |
| PostHog | `POSTHOG_API_KEY`, `POSTHOG_HOST` (O-005 decides hosting) |
| Sentry | `SENTRY_DSN` |
| RevenueCat | `REVENUECAT_WEBHOOK_SECRET` |
| CSAM scanning | `CSAM_PROVIDER`, `CSAM_API_KEY`, `CSAM_ENDPOINT` (adapters still to implement, D-132) |
| Apple App Attest / Play Integrity | `APPLE_TEAM_ID`, `PLAY_INTEGRITY_CREDENTIALS_FILE` |
| Apple / Google sign-in | Supabase Auth provider config (`supabase/config.toml` or dashboard); mobile `EXPO_PUBLIC_GOOGLE_*`, `GOOGLE_IOS_URL_SCHEME` |
| Deep links | `APPLE_TEAM_ID`, `ANDROID_SHA256_CERT_FINGERPRINTS`, `SITE_URL` (admin) |

## 5. Checks

```bash
make verify            # lint, types, API tests (real Postgres in Docker), mobile tests, contract diff
make load-test         # k6 pilot scenario (needs k6 + tokens.txt, see tests/load/README.md)
cd services/api && uv run python -m cookcircle_api.cli ml-simulate && uv run python -m cookcircle_api.cli ml-train
```

## 6. Resetting

```bash
supabase db reset      # wipes local data (asks first); then `make db-setup` and seed again
```

After merging branches that add migrations, check `cd services/api && uv run alembic current` against `uv run alembic heads`; if re-chaining made the database skip a revision, `alembic stamp <last good>` then `alembic upgrade head`.
