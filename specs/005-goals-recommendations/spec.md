# 005 · Recommendations engine (server)

**Epic:** E05 · **PRD:** FR-04, FR-05, FR-06, §13 · **Decisions:** D-050, D-051, D-055, D-056
**Tests:** `tests/test_recommendation_engine.py` (pure), `tests/test_recommendations_api.py` (real Postgres) — T22, T31

## Scope
- `POST /v1/recommendations` returns a Today top 5 plus Netflix-style rows (because you cooked, use soon,
  cook with what you have, quick, trending, new, favourite cuisine, explore cuisine), each card with
  quantity-aware coverage, a grounded reason key + params, notes (halal sourcing) and an impression id.
- `POST /v1/recommendations/feedback` (open, dwell, save, unsave, skip, hide) and `/feedback/{id}/undo`.
- `GET /v1/me/saved-recipes`.
- Worker: `cook.confirmed` → feedback + taste update; hourly `recs.refresh_stats`; nightly `recs.refresh_similarity`.

## Funnel (D-055)
1. Eligibility — diet pattern, exclusions, own + household-shared allergens (unknown status blocks), disliked
   ingredients, hidden, skipped today, cuisine filter, only published Tier 3 catalog + the household's own Tier 0.
2. Candidate sources — pantry, use_soon, because_you_cooked, taste, trending (k ≥ 5 households), quick, fresh, explore.
3. Ranking — §13 base weights with disabled-component renormalisation + context (meal type × time of day,
   weekday/weekend), Bayesian quality prior, novelty, repeat and fatigue penalties, spice and missing penalties.
   Feature vectors are logged per impression for learning-to-rank (Cycle 5).
4. Re-ranking — MMR diversity (λ 0.75); one Thompson-sampling exploration slot with logged propensity.
5. Rows — personal rows first; a recipe appears in at most 3 places.

## Acceptance
- Incompatible recipes never appear, even with a full pantry (engine + API tests).
- "Use what we have" returns only fully stocked recipes; empty is honest.
- Unknown amounts are "check amount", never "have".
- Without `personalization` consent: no history, no taste learning, no exploration; ranking_mode deterministic.
- Skip lasts today only and is undoable; hide is undoable; undo keeps history.
- Rate limit: 10 per minute, then 429 with Retry-After (T22).
- Aggregates (trending, co-cook) use consenting households only; trending needs ≥ 5 households.
