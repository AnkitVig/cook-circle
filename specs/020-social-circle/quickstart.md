# Quickstart: validating Social Circle release 1

## Prerequisites
- Docker Desktop running (testcontainers Postgres)
- `make setup` once

## Automated validation
```
make verify                                   # lint, typecheck, all API + mobile tests, contract drift
cd services/api && uv run pytest -q tests/test_social_share.py tests/test_circles.py tests/test_gatherings.py
pnpm --filter mobile test -- cooking-card gathering-model
```

## Acceptance → test map

| PRD test | Scenario | Test |
| --- | --- | --- |
| T53 | Suggestion invisible until confirmed; removed dishes absent; cards expire after 24 h / 7 d unless kept | `test_social_share.py::test_t53_*`, `cooking-card.test.ts` |
| T54 | Default audience is followers; circle posts unreadable by non-members (API + RLS) | `test_social_share.py::test_t54_*` |
| T55 | No intake, targets, pantry quantities or household name in post, circle or gathering payloads | `test_social_share.py::test_t55_*`, `test_gatherings.py::test_t55_*` |
| T56 | Leave/remove revokes feed, post and gathering access immediately | `test_circles.py::test_t56_*` |
| T57 | Links single-use, expiring, refused for blocked redeemers | `test_circles.py::test_t57_*` |
| T58 | Address only for accepted guests; link guests pending; purged 7 days after | `test_gatherings.py::test_t58_*` |
| T59 | Dietary notes host-only | `test_gatherings.py::test_t59_*` |
| — | Waitlist promotion; one slot per guest; slot race; limit never exceeded | `test_gatherings.py` |

## Manual walkthrough (two simulator accounts, switches on in admin)
1. Account A: Community → **Share** → *What I'm cooking* → Tonight → remove one suggested dish → audience Friends → preview → Share. Account B (a follower) sees it; account C (not a follower) does not.
2. A: create the circle "Sunday Potluck Crew", invite B from Friends, create a link and open it as C. C joins.
3. A: **Plan a gathering** → Potluck, Saturday 6:00 pm, neighbourhood "Leslieville", address, limit 2, slots Main/Dessert/Drinks, invite the circle. B taps Going → sees the address. C (link guest) taps Going → "Waiting for host". A approves C. A third guest is waitlisted.
4. B shares a dietary note; C can't see it; A can.
5. Turn `social.gatherings.enabled` off: the Gatherings entries disappear and API calls return 404 `feature_disabled`.
