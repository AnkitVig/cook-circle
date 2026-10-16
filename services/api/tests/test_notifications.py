"""Notification fan-out: T43 grouping, push caps, quiet hours, preferences (E15-T02; gap 18)."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from cookcircle_api.worker import drain
from tests.conftest import User
from tests.social_helpers import cook_event, follow, member, post, set_switches

FORBIDDEN_IN_PUSH = ("kcal", "calorie", "protein", "carb", "fat", "weight", "intake", "target")


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    yield
    await set_switches(owner_sql, False)


@pytest.fixture
def pushes(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Capture Expo sends (no network in tests)."""
    sent: list[dict[str, Any]] = []

    async def fake_send(session: Any, user_id: str, title: str, body: str, data: dict[str, Any]) -> int:
        sent.append({"user_id": user_id, "title": title, "body": body, "data": data})
        return 1

    monkeypatch.setattr("cookcircle_api.notifications.push.send_to_user", fake_send)
    return sent


def for_user(sent: list[dict[str, Any]], user: User) -> list[dict[str, Any]]:
    return [p for p in sent if p["user_id"] == str(user.id)]


async def test_t43_twenty_reactions_in_ten_minutes_make_one_push_and_one_row(
    new_user, owner_sql, pushes
) -> None:
    author, _ = await member(new_user)
    p = await post(author, await cook_event(owner_sql, author))
    fans = [await member(new_user, name=f"Fan {i:02d}") for i in range(20)]
    for fan, _ in fans:
        assert (await fan.put(f"/v1/posts/{p['id']}/reaction", json={"kind": "yum"})).status_code == 204
    await drain()
    inbox = (await author.get("/v1/notifications")).json()
    reactions = [n for n in inbox["items"] if n["kind"] == "reaction"]
    assert len(reactions) == 1 and reactions[0]["actor_count"] == 20
    assert reactions[0]["summary"].endswith("and 19 others reacted to your cook")
    assert len(reactions[0]["actors"]) == 3 and inbox["unread_count"] == 1
    mine = for_user(pushes, author)
    assert len(mine) == 1
    assert not any(word in mine[0]["body"].lower() for word in FORBIDDEN_IN_PUSH)
    rows = await owner_sql(
        "select count(*) from app.notifications where recipient_id = :u and kind = 'reaction'",
        {"u": str(author.id)},
    )
    assert rows[0][0] == 1


async def test_daily_push_cap_is_five_social_pushes(new_user, owner_sql, pushes) -> None:
    author, _ = await member(new_user)
    fan, _ = await member(new_user)
    posts = [await post(author, await cook_event(owner_sql, author)) for _ in range(6)]
    for p in posts:
        await fan.put(f"/v1/posts/{p['id']}/reaction", json={})
    await drain()
    assert len((await author.get("/v1/notifications")).json()["items"]) == 6  # in-app is never capped
    assert len(for_user(pushes, author)) == 5
    skipped = await owner_sql(
        "select count(*) from app.notifications where recipient_id = :u and push_state = 'skipped'",
        {"u": str(author.id)},
    )
    assert skipped[0][0] == 1


async def test_quiet_hours_defer_the_push(new_user, owner_sql, pushes) -> None:
    author, _ = await member(new_user)
    fan, _ = await member(new_user)
    now = datetime.now(ZoneInfo("America/Toronto"))
    minute = now.hour * 60 + now.minute
    response = await author.put(
        "/v1/me/notification-preferences",
        json=[
            {
                "kind": "social",
                "channel": "push",
                "enabled": True,
                "quiet_start": (minute - 30) % 1440,
                "quiet_end": (minute + 60) % 1440,
            }
        ],
    )
    assert response.status_code == 200, response.text
    p = await post(author, await cook_event(owner_sql, author))
    await fan.put(f"/v1/posts/{p['id']}/reaction", json={})
    await drain()
    assert for_user(pushes, author) == []
    state = await owner_sql(
        "select push_state from app.notifications where recipient_id = :u", {"u": str(author.id)}
    )
    assert state[0][0] == "deferred"
    later = await owner_sql(
        "select available_at > now() + interval '55 minutes' from app.jobs where kind = 'notifications.push'"
        " and status = 'pending' and payload->>'notification_id' = (select id::text from app.notifications"
        " where recipient_id = :u)",
        {"u": str(author.id)},
    )
    assert later[0][0] is True


async def test_per_kind_preferences_and_mark_read(new_user, owner_sql, pushes) -> None:
    author, _ = await member(new_user)
    fan, _ = await member(new_user)
    prefs = await author.put(
        "/v1/notifications/preferences",
        json=[
            {"kind": "reaction", "channel": "in_app", "enabled": False},
            {"kind": "comment", "channel": "push", "enabled": False},
        ],
    )
    assert prefs.status_code == 200
    effective = {(x["kind"], x["channel"]): x["enabled"] for x in prefs.json()}
    assert effective[("reaction", "in_app")] is False and effective[("system", "in_app")] is True
    p = await post(author, await cook_event(owner_sql, author))
    await fan.put(f"/v1/posts/{p['id']}/reaction", json={})
    await fan.post(f"/v1/posts/{p['id']}/comments", json={"body": "Lovely"})
    await drain()
    inbox = (await author.get("/v1/notifications")).json()
    assert [n["kind"] for n in inbox["items"]] == ["comment"]
    assert for_user(pushes, author) == []  # comment pushes off for this person
    assert (await author.post("/v1/notifications/read", json={})).json()["updated"] == 1
    assert (await author.get("/v1/notifications")).json()["unread_count"] == 0
    # A new comment after reading starts a new row rather than reviving the read one.
    await fan.post(f"/v1/posts/{p['id']}/comments", json={"body": "Again"})
    await drain()
    assert len((await author.get("/v1/notifications")).json()["items"]) == 2


async def test_blocked_or_muted_actors_do_not_notify(new_user, owner_sql, pushes) -> None:
    author, _ = await member(new_user)
    pest, pest_h = await member(new_user)
    p = await post(author, await cook_event(owner_sql, author))
    await author.put(f"/v1/mutes/{pest_h}")
    await pest.put(f"/v1/posts/{p['id']}/reaction", json={})
    await drain()
    assert (await author.get("/v1/notifications")).json()["items"] == []


async def test_follow_and_follow_request_notifications(new_user, pushes) -> None:
    public_user, public_h = await member(new_user)
    private_user, private_h = await member(new_user, private=True)
    fan, _ = await member(new_user, name="Maya")
    await follow(fan, public_h)
    await follow(fan, private_h)
    await drain()
    assert (await public_user.get("/v1/notifications")).json()["items"][0][
        "summary"
    ] == "Maya started following you"
    assert (await private_user.get("/v1/notifications")).json()["items"][0]["kind"] == "follow_request"
