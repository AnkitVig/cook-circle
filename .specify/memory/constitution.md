# CookCircle Constitution

## Core Principles

### I. Separate Events

A purchase is not stock, and cooking is not eating. The system MUST NOT infer one event from
another. Only an explicit user confirmation changes stock or intake.

### II. Privacy Scopes

Personal targets and intake are private to the user. Pantry and cook records are shared with the
household. No member sees another member's nutrition. Diary, receipt and target data MUST NOT
appear in logs, analytics or AI prompts beyond what a feature strictly needs.

### III. Truthful Data

Quantities are Decimal. A missing nutrient is null, never zero. Estimates are labelled. A
nutrition snapshot is immutable once anything references it.

### IV. Deterministic Safety

Allergies and exclusions, permissions, stock locks and nutrition maths MUST be computed in code.
They are never delegated to an AI or learned model. Models may only re-rank or explain an
already-eligible set. Every AI feature has a deterministic fallback and a kill switch.

### V. Shared Mutations

Every mutation of shared state has an authorization check, an idempotency key and one
transaction. Rows are locked in a stable order. No network calls happen while locks are held.

### VI. Contracts

FastAPI's OpenAPI schema is the source of truth. The TypeScript client is generated, never
hand-edited. Database changes are additive: expand, backfill, then contract.

### VII. Evidence

Every acceptance criterion maps to a test ID. Scope, stock and nutrition tests run on real
Postgres. A check MUST NOT be reported as passing unless it actually ran.

### VIII. Inclusive and Humane

Every gesture has a button alternative, and every action has a screen-reader label. The product
MUST NOT use guilt-based streaks or extreme-diet nudges.

### IX. Scope Discipline

Build only what `docs/task-list.md` schedules. No speculative infrastructure (Kubernetes, Kafka,
a separate vector database, microservices) before its documented trigger in
`docs/decisions.md`.

### X. Content Rights

Only rights-cleared recipes and images are used. Licence flags are respected for display,
storage, offline use and training.

### XI. Secure by Default

Follow OWASP ASVS and MASVS, and Apple's App Store Review Guidelines:

- Offer Sign in with Apple whenever any other social login exists.
- Provide in-app account deletion.
- Ship an accurate privacy manifest and privacy labels.
- Give UGC report, block and filter controls.
- No tracking without App Tracking Transparency consent.

Secrets come only from the environment or a secret store, never from the repo or the app bundle.
External services are optional and MUST disable themselves cleanly when not configured.

## Security and Platform Requirements

- Authentication tokens are stored only in platform secure storage. Sign-out revokes the session
  and purges cached personal data.
- The API verifies signature, algorithm, issuer, audience and expiry on every token. It ignores
  any user identifier supplied in a request body.
- Database access uses non-owner roles without BYPASSRLS for user traffic. Row-level security and
  domain checks both enforce user and household scope.
- Every privileged staff action writes an audit record. Staff access requires MFA.
- Rate limits apply to authentication, invites, recommendations, AI calls and social writes.

## Development Workflow and Quality Gates

- Every change passes `make verify` (lint, typecheck, tests, contract diff) before merge.
- Diffs touching auth, pantry, intake, analytics, logging, social or chat get a privacy review.
- Every non-trivial product or architecture decision is logged in `docs/decisions.md`. Decisions
  covered by the PRD's required ADRs also get a full ADR in `docs/architecture/`.
- A human owner merges to `main` and approves production releases.

## Governance

This constitution outranks all other project guidance except the human owner. Changing a
principle requires an ADR and the human owner's approval. Versions follow semantic versioning:
MAJOR for a removed or redefined principle, MINOR for a new principle or materially expanded
guidance, PATCH for clarifications. Reviews check compliance with every principle; any deviation
needs a logged decision.

**Version**: 1.0.0 | **Ratified**: 2026-10-15 | **Last Amended**: 2026-10-15
