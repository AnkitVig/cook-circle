# 015 · Following feed and notification fan-out (E15-T01, E15-T02)

**Status:** API built and tested behind `social.enabled`; "For you" also needs `social.for_you.enabled`. Phase 1 only (gap 16): the Phase 2 triggers (materialized `feed_items`, Valkey counters) are E15-T04.
**PRD:** gap 16, gap 18, gap 23. Tests T40, T41, T43.
**Decisions used:** D-035, D-056, D-062. **Decisions made:** D-164, D-165, D-171, D-172, D-174, D-177.

## Following feed (E15-T01)

`GET /v1/feed?cursor=&limit=` is fan-out on read. It returns your own posts plus those of the people you follow, newest first, with keyset pagination on `(created_at, id)`. The cursor is an opaque base64 string of the last row's pair, so posts that arrive between page loads never cause a duplicate or a gap (T41). An invalid cursor returns 422.

Excluded from the feed:
- blocked authors in either direction, checked on every read. A follow row left by a follow-then-block race still never shows a post. Blocks and follows also take a per-pair advisory lock (T40).
- muted authors
- posts that are hidden, held or deleted
- private accounts you don't follow (by construction)

Counters come from `activity_counters`, which the worker writes from outbox events and recomputes from source rows (D-164).

**Cold start (gap 23, D-174):** when the first page has no posts from anyone else, the response adds `cooked_this_week`. It holds public posts from the last 7 days, from public accounts, that are not blocked, muted, held or flagged for integrity, and whose recipe is Tier 3, or Tier 2 with complete nutrition and at least 3 reactions. They are ordered by engagement, then recency, up to 10. The tab is never empty.

**For you (D-056, D-177):** `GET /v1/feed/for-you` returns 404 `feature_disabled` unless the switch is on. Candidates are public posts from the last 14 days from public accounts that aren't yours, with the same block, mute and hold filters plus integrity filters: no open high or urgent case, no posting restriction, no watch-list match. The score is 0.45 recency + 0.30 engagement (log reactions and comments) + 0.15 household cuisine affinity + 0.10 if you follow the author, with at most two posts per author. Nothing is ever sorted by calories.

## Notifications (E15-T02)

Table `notifications`: `(recipient_id, kind, group_key, actor_ids[], actor_count, object_ref, data, read_at, pushed_at, push_state)`. Kinds: reaction, comment, reply, follow, follow_request, tag, system.

- **Written only by the worker** from outbox topics: `social.reaction_changed`, `social.comment_changed`, `social.followed`, `social.follow_requested`, `social.tagged` and `notifications.deliver` (system notices for moderation and rights).
- **Grouping:** an event with the same `group_key` (for example `reaction:activity:<id>`) as an unread row created within the last 15 minutes merges into that row. The actor is added and `actor_count` goes up. Only a new row queues a push. 20 reactions in 10 minutes therefore produce one row and one push (T43).
- **Preferences (D-171):** a per-kind toggle in `social_notification_prefs` (`GET/PUT /v1/notifications/preferences`) applies first. Otherwise the `social` row in `notification_preferences` decides, which is also where channel master switches and quiet hours live (`/v1/me/notification-preferences`). If neither exists, in-app and push are on and email is off. System notices always reach the in-app inbox.
- **Push (D-172):** sent through `notifications/push.py` (Expo), and only while `notifications.push.enabled` is on. Each person gets at most **5 social pushes per local day**; system notices are not capped. During quiet hours the push is **deferred** to the end of the window. Push text is a neutral summary ("Maya and 4 others reacted to your cook") and never contains nutrition, weight or household data. Muted and blocked actors never notify.
- **API:** `GET /v1/notifications?cursor=` returns items with up to three actor cards and `unread_count`. `POST /v1/notifications/read {ids?}` marks the given notifications read, or all of them when `ids` is omitted.

## Acceptance → tests

| Acceptance | Test |
| --- | --- |
| T40: blocked posts never appear, even after a follow-then-block race | `test_feed.py::test_t40_blocked_authors_never_appear_even_after_a_follow_then_block_race` |
| T41: page 2 has no duplicates or gaps when posts arrive; ties broken by id | `test_feed.py::test_t41_page_two_has_no_duplicates_or_gaps_when_new_posts_arrive` |
| Empty feed shows "Cooked this week" | `test_feed.py::test_empty_feed_shows_cooked_this_week_from_tier_3_and_good_tier_2` |
| For you: switch-gated, ranked, integrity-filtered | `test_feed.py::test_for_you_is_switch_gated_ranked_and_integrity_filtered` |
| T43: 20 reactions in 10 minutes → one push and one in-app row | `test_notifications.py::test_t43_twenty_reactions_in_ten_minutes_make_one_push_and_one_row` |
| 5 social pushes per day | `test_notifications.py::test_daily_push_cap_is_five_social_pushes` |
| Quiet hours defer the push | `test_notifications.py::test_quiet_hours_defer_the_push` |
| Per-kind preferences; mark read | `test_notifications.py::test_per_kind_preferences_and_mark_read` |
| Muted or blocked actors don't notify | `test_notifications.py::test_blocked_or_muted_actors_do_not_notify` |
| Follow and request notifications | `test_notifications.py::test_follow_and_follow_request_notifications` |

## Known gaps

- No weekly email digest.
- Phase 2 (`feed_items`, Valkey counters) waits for its trigger: feed p95 above 300 ms or more than 30% of database CPU.
- "For you" uses hand weights. A learned model (cook-from-post, saves) needs logged post impressions, which are not yet recorded.
