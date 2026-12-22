"""Friend chat (E18; D-070, D-071, gap 22, gap 25): eligibility, privacy, safety, delivery, retention."""

import json
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from cookcircle_api.db import scoped_session
from cookcircle_api.worker import drain
from tests.conftest import User
from tests.kitchen import join_household
from tests.social_helpers import follow, member, set_switches

SWITCHES = ("social.enabled", "chat.enabled", "chat.attachments.enabled")


@pytest.fixture(autouse=True)
async def chat_on(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True, SWITCHES)
    yield
    await set_switches(owner_sql, False, SWITCHES)


@pytest.fixture
def pushes(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    async def fake_send(session: Any, user_id: str, title: str, body: str, data: dict[str, Any]) -> int:
        if data.get("kind") == "message":
            sent.append({"user_id": user_id, "body": body})
        return 1

    monkeypatch.setattr("cookcircle_api.notifications.push.send_to_user", fake_send)
    return sent


async def friends(new_user: Any, name: str = "Friend") -> tuple[User, User]:
    a, a_h = await member(new_user, name=f"{name} A")
    b, b_h = await member(new_user, name=f"{name} B")
    await follow(a, b_h)
    await follow(b, a_h)
    return a, b


async def dm(a: User, b: User) -> dict[str, Any]:
    response = await a.post("/v1/chat/conversations", json={"kind": "direct", "member_ids": [str(b.id)]})
    assert response.status_code == 201, response.text
    return dict(response.json())


async def send(user: User, cid: str, body: str = "hello", **extra: Any) -> Any:
    return await user.post(f"/v1/chat/conversations/{cid}/messages", json={"body": body, **extra})


async def test_photo_sends_need_the_attachments_switch(new_user, owner_sql) -> None:
    """D-230: photos are refused while `chat.attachments.enabled` is off; text still sends."""
    a, b = await friends(new_user)
    conv = await dm(a, b)
    asset = await chat_asset(owner_sql, a)
    await set_switches(owner_sql, False, ["chat.attachments.enabled"])
    refused = await send(a, conv["id"], "with photo", media_id=asset)
    assert refused.status_code == 404 and refused.json()["code"] == "feature_disabled"
    assert (await send(a, conv["id"], "text only")).status_code == 201


async def handle_of(user: User) -> str:
    return str((await user.get("/v1/me/public-profile")).json()["handle"])


async def test_switch_off_is_feature_disabled(new_user, owner_sql) -> None:
    a, b = await friends(new_user)
    await set_switches(owner_sql, False, ["chat.enabled"])
    for response in (
        await a.get("/v1/chat/conversations"),
        await a.post("/v1/chat/conversations", json={"member_ids": [str(b.id)]}),
    ):
        assert response.status_code == 404 and response.json()["code"] == "feature_disabled"


async def test_eligibility_matrix(new_user) -> None:
    a, b = await friends(new_user)
    assert (await dm(a, b))["kind"] == "direct"
    again = await dm(b, a)  # one thread per pair, from either side
    assert again["id"] == (await dm(a, b))["id"]

    one_way, one_way_h = await member(new_user)
    fan, _ = await member(new_user)
    await follow(fan, one_way_h)
    for x, y in ((fan, one_way), (one_way, fan)):
        refused = await x.post("/v1/chat/conversations", json={"member_ids": [str(y.id)]})
        assert refused.status_code == 403 and refused.json()["code"] == "not_eligible"

    stranger: User = await new_user()
    assert (
        await a.post("/v1/chat/conversations", json={"member_ids": [str(stranger.id)]})
    ).status_code == 403

    # Household members chat without public profiles or follows.
    owner: User = await new_user()
    partner: User = await new_user()
    await join_household(owner, partner)
    assert (await dm(owner, partner))["members"][0]["display_name"]

    # A block (either direction) prevents new conversations.
    c, d = await friends(new_user, "Blocky")
    await d.put(f"/v1/blocks/{await handle_of(c)}")
    for x, y in ((c, d), (d, c)):
        assert (await x.post("/v1/chat/conversations", json={"member_ids": [str(y.id)]})).status_code == 403


async def test_groups_are_mutual_follows_and_at_most_ten(new_user) -> None:
    host, host_h = await member(new_user)
    pals = []
    for _ in range(3):
        pal, pal_h = await member(new_user)
        await follow(host, pal_h)
        await follow(pal, host_h)
        pals.append(pal)
    group = await host.post(
        "/v1/chat/conversations",
        json={"kind": "group", "title": "Dal club", "member_ids": [str(p.id) for p in pals]},
    )
    assert group.status_code == 201 and len(group.json()["members"]) == 4
    outsider, _ = await member(new_user)
    refused = await host.post(
        "/v1/chat/conversations", json={"kind": "group", "member_ids": [str(pals[0].id), str(outsider.id)]}
    )
    assert refused.status_code == 403
    too_many = await host.post(
        "/v1/chat/conversations", json={"kind": "group", "member_ids": [str(uuid.uuid4()) for _ in range(10)]}
    )
    assert too_many.status_code == 422
    left = await pals[0].post(f"/v1/chat/conversations/{group.json()['id']}/leave")
    assert left.status_code == 204
    assert (await pals[0].get(f"/v1/chat/conversations/{group.json()['id']}")).status_code == 404


async def test_non_members_cannot_read_through_api_or_rls(new_user, staff) -> None:
    a, b = await friends(new_user)
    conv = await dm(a, b)
    msg = (await send(a, conv["id"], "private words")).json()
    outsider, _ = await member(new_user)
    moderator: User = await staff("trust_safety")
    for who in (outsider, moderator):
        assert (await who.get(f"/v1/chat/conversations/{conv['id']}")).status_code in (403, 404)
        assert (await who.get(f"/v1/chat/conversations/{conv['id']}/messages")).status_code in (403, 404)
        assert (await who.get(f"/v1/chat/messages/{msg['id']}/attachment/320")).status_code in (403, 404)
    for who, aal in ((outsider, None), (moderator, "aal2")):
        async with scoped_session(who.id, None, aal) as session:
            for table, column in (
                ("messages", "conversation_id"),
                ("conversations", "id"),
                ("conversation_members", "conversation_id"),
            ):
                sql = f"select count(*) from app.{table} where {column} = :c"  # noqa: S608
                rows = (await session.execute(text(sql), {"c": conv["id"]})).scalar_one()
                assert rows == 0, (table, aal)
    listed = (await b.get("/v1/chat/conversations")).json()
    assert listed[0]["last_message"]["preview"] == "private words" and listed[0]["unread"] == 1


async def test_send_edit_delete_and_tombstones(new_user, owner_sql) -> None:
    a, b = await friends(new_user)
    conv = await dm(a, b)
    first = (await send(a, conv["id"], "Dinner at 7?")).json()
    edited = await a.patch(f"/v1/chat/messages/{first['id']}", json={"body": "Dinner at 7:30?"})
    assert edited.status_code == 200 and edited.json()["edited_at"] is not None
    assert (await b.patch(f"/v1/chat/messages/{first['id']}", json={"body": "hijack"})).status_code == 404
    await owner_sql(
        "update app.messages set created_at = now() - interval '16 minutes' where id = :m", {"m": first["id"]}
    )
    late = await a.patch(f"/v1/chat/messages/{first['id']}", json={"body": "too late"})
    assert late.status_code == 409 and late.json()["code"] == "edit_window_closed"
    assert (await a.delete(f"/v1/chat/messages/{first['id']}")).status_code == 204
    page = (await b.get(f"/v1/chat/conversations/{conv['id']}/messages")).json()
    assert page["items"][0]["deleted"] is True and page["items"][0]["body"] is None
    assert page["items"][0]["display"] == "Message deleted"
    assert (await send(a, conv["id"], "")).status_code == 422
    assert (await send(a, conv["id"], "x" * 2001)).status_code == 422
    read = await b.post(f"/v1/chat/conversations/{conv['id']}/read", json={"message_id": first["id"]})
    assert read.status_code == 204
    assert (await b.get(f"/v1/chat/conversations/{conv['id']}")).json()["unread"] == 0


async def test_block_ends_the_dm_for_both(new_user) -> None:
    a, b = await friends(new_user)
    conv = await dm(a, b)
    assert (await send(b, conv["id"])).status_code == 201
    await a.put(f"/v1/blocks/{await handle_of(b)}")
    for who in (a, b):
        state = (await who.get(f"/v1/chat/conversations/{conv['id']}")).json()
        assert state["ended"] is True and state["can_send"] is False
        refused = await send(who, conv["id"])
        assert refused.status_code == 403 and refused.json()["code"] == "conversation_closed"


async def test_report_copies_the_message_and_ten_around_it_into_a_case(new_user, owner_sql, staff) -> None:
    a, b = await friends(new_user)
    conv = await dm(a, b)
    ids = []
    for i in range(15):
        sender = a if i % 2 else b
        ids.append((await send(sender, conv["id"], f"line {i}")).json()["id"])
        await owner_sql(
            "update app.messages set created_at = now() - make_interval(secs => :s) where id = :m",
            {"s": 100 - i, "m": ids[-1]},
        )
    reported = ids[9]  # sent by a
    assert (
        await a.post(f"/v1/chat/messages/{reported}/report", json={"reason": "harassment"})
    ).status_code == 422
    response = await b.post(
        f"/v1/chat/messages/{reported}/report", json={"reason": "harassment", "details": "x"}
    )
    assert response.status_code == 201
    case = await owner_sql(
        "select id, evidence, target_owner_id, priority from app.moderation_cases where target_id = :t",
        {"t": reported},
    )
    snapshot = case[0][1]["chat_snapshot"]
    bodies = [m["body"] for m in snapshot["messages"]]
    assert len(bodies) == 11 and bodies == [f"line {i}" for i in range(4, 15)]
    assert [m["reported"] for m in snapshot["messages"]].count(True) == 1
    assert str(case[0][2]) == str(a.id) and case[0][3] == "high"
    moderator: User = await staff("trust_safety")
    detail = (await moderator.get(f"/v1/admin/moderation/cases/{case[0][0]}")).json()
    assert detail["evidence"]["chat_snapshot"]["reported_message_id"] == reported
    assert detail["target_preview"] is None  # staff never read the conversation itself
    removed = await moderator.post(
        f"/v1/admin/moderation/cases/{case[0][0]}/actions", json={"action": "remove"}
    )
    assert removed.status_code == 200
    page = (await b.get(f"/v1/chat/conversations/{conv['id']}/messages?limit=100")).json()["items"]
    assert next(m for m in page if m["id"] == reported)["deleted"] is True
    # The general report endpoint takes chat messages too.
    other = await b.post(
        "/v1/reports", json={"target_type": "message", "target_id": ids[11], "reason": "spam"}
    )
    assert other.status_code == 201


async def test_push_says_who_but_not_what_unless_opted_in(new_user, pushes) -> None:
    a, b = await friends(new_user, "Maya")
    conv = await dm(a, b)
    await send(a, conv["id"], "my secret recipe tip")
    await drain()
    mine = [p for p in pushes if p["user_id"] == str(b.id)]
    assert len(mine) == 1 and mine[0]["body"] == "New message from Maya A"
    inbox = (await b.get("/v1/notifications")).json()["items"]
    assert any(n["kind"] == "message" for n in inbox) and "secret" not in json.dumps(inbox)
    await b.post("/v1/notifications/read", json={})
    prefs = await b.put(
        "/v1/notifications/preferences",
        json=[{"kind": "message_preview", "channel": "push", "enabled": True}],
    )
    assert prefs.status_code == 200
    await send(a, conv["id"], "second tip")
    await drain()
    assert [p["body"] for p in pushes if p["user_id"] == str(b.id)][
        -1
    ] == "New message from Maya A: second tip"
    # A muted conversation stays silent.
    await b.post("/v1/notifications/read", json={})
    await b.put(f"/v1/chat/conversations/{conv['id']}/mute", json={"muted": True})
    await send(a, conv["id"], "third")
    await drain()
    assert len([p for p in pushes if p["user_id"] == str(b.id)]) == 2


async def test_realtime_broadcast_after_commit_ids_only(new_user, monkeypatch) -> None:
    from pydantic import SecretStr

    from cookcircle_api.chat import jobs as chat_jobs
    from cookcircle_api.settings import get_settings

    calls: list[dict[str, Any]] = []

    async def fake_post(url: str, headers: dict[str, str], body: dict[str, Any]) -> None:
        calls.append({"url": url, "headers": headers, "body": body})

    monkeypatch.setattr(chat_jobs, "_post", fake_post)
    a, b = await friends(new_user)
    conv = await dm(a, b)
    await send(a, conv["id"], "not in the broadcast")
    await drain()
    assert calls == []  # no Supabase secret configured: a clean no-op (D-091)
    configured = get_settings().model_copy(update={"supabase_secret_key": SecretStr("test-secret")})
    monkeypatch.setattr(chat_jobs, "get_settings", lambda: configured)
    msg = (await send(a, conv["id"], "also not in the broadcast")).json()
    await drain()
    assert len(calls) == 1
    sent = calls[0]["body"]["messages"][0]
    assert calls[0]["url"].endswith("/realtime/v1/api/broadcast")
    assert (
        sent["topic"] == f"chat:{conv['id']}"
        and sent["private"] is True
        and sent["event"] == "message.created"
    )
    assert sent["payload"]["message_id"] == msg["id"]
    assert "broadcast" not in json.dumps(sent)  # message text never leaves through Realtime


async def test_realtime_channel_authorization_function(new_user, database) -> None:
    a, b = await friends(new_user)
    conv = await dm(a, b)
    outsider, _ = await member(new_user)
    engine = create_async_engine(database["MIGRATION_DATABASE_URL"])
    try:
        for who, expected in ((a, True), (b, True), (outsider, False)):
            async with engine.begin() as conn:
                await conn.execute(
                    text("select set_config('request.jwt.claims', :c, true)"),
                    {"c": json.dumps({"sub": str(who.id)})},
                )
                allowed = (
                    await conn.execute(text("select chat_rt.can_receive(:t)"), {"t": f"chat:{conv['id']}"})
                ).scalar_one()
                assert allowed is expected
                bad = (await conn.execute(text("select chat_rt.can_receive('chat:not-a-uuid')"))).scalar_one()
                assert bad is False
    finally:
        await engine.dispose()


async def test_attachments_are_private_and_member_only(new_user, owner_sql, monkeypatch, tmp_path) -> None:
    from cookcircle_api import storage
    from cookcircle_api.media.service import private_key
    from cookcircle_api.settings import get_settings

    monkeypatch.setattr(get_settings(), "model_dir", str(tmp_path / "models"))
    a, b = await friends(new_user)
    conv = await dm(a, b)

    async def asset(visibility: str, state: str) -> str:
        return await chat_asset(owner_sql, a, visibility=visibility, state=state)

    for bad in (await asset("public", "published"), await asset("private", "pending")):
        assert (await send(a, conv["id"], "pic", media_id=bad)).status_code == 422
    good = await asset("private", "clean")
    await storage.put(
        get_settings().storage_private_bucket, private_key(a.id, uuid.UUID(good), 320), b"webp", "image/webp"
    )
    msg = (await a.post(f"/v1/chat/conversations/{conv['id']}/messages", json={"media_id": good})).json()
    assert msg["has_attachment"] is True
    fetched = await b.get(f"/v1/chat/messages/{msg['id']}/attachment/320")
    assert fetched.status_code == 200 and fetched.content == b"webp"
    outsider, _ = await member(new_user)
    assert (await outsider.get(f"/v1/chat/messages/{msg['id']}/attachment/320")).status_code == 404


async def test_attestation_and_first_message_limit(new_user, monkeypatch) -> None:
    from cookcircle_api.chat import service
    from cookcircle_api.common.ratelimit import Limit
    from cookcircle_api.settings import get_settings

    a, b = await friends(new_user)
    monkeypatch.setenv("ATTESTATION_ENFORCE", "true")
    get_settings.cache_clear()
    try:
        refused = await a.post("/v1/chat/conversations", json={"member_ids": [str(b.id)]})
        assert refused.status_code == 403 and refused.json()["code"] == "attestation_required"
    finally:
        monkeypatch.delenv("ATTESTATION_ENFORCE")
        get_settings.cache_clear()
    monkeypatch.setattr(service, "FIRST_MESSAGE_LIMIT", Limit(f"chat.first_test.{uuid.uuid4().hex}", 3600, 1))
    conv = await dm(a, b)
    assert (await send(a, conv["id"])).status_code == 201
    assert (await send(a, conv["id"])).status_code == 201  # not a first message: only `chat.message` applies
    c, _ = await member(new_user)
    await follow(a, await handle_of(c))
    await follow(c, await handle_of(a))
    second = await dm(a, c)
    limited = await send(a, second["id"])
    assert limited.status_code == 429


async def test_retention_deletes_messages_after_12_months(new_user, owner_sql) -> None:
    from cookcircle_api.chat.jobs import retention
    from cookcircle_api.db import worker_session

    a, b = await friends(new_user)
    conv = await dm(a, b)
    old = (await send(a, conv["id"], "ancient")).json()["id"]
    fresh = (await send(a, conv["id"], "recent")).json()["id"]
    await owner_sql(
        "update app.messages set created_at = now() - interval '13 months' where id = :m", {"m": old}
    )
    async with worker_session() as session:
        await retention(session, {})
    left = await owner_sql("select id from app.messages where id in (:a, :b)", {"a": old, "b": fresh})
    assert [str(r[0]) for r in left] == [fresh]


async def test_account_deletion_shows_deleted_user_and_removes_content(new_user, owner_sql) -> None:
    a, b = await friends(new_user)
    conv = await dm(a, b)
    await send(a, conv["id"], "from soon-deleted")
    await send(b, conv["id"], "reply")
    assert (await a.post("/v1/me/deletion")).status_code == 202
    await owner_sql(
        "update app.privacy_requests set due_at = now() - interval '1 minute' where user_id = :u",
        {"u": str(a.id)},
    )
    await owner_sql(
        "update app.jobs set available_at = now() where kind = 'privacy.delete_account' and payload->>'user_id' = :u",
        {"u": str(a.id)},
    )
    await drain()
    state = (await b.get(f"/v1/chat/conversations/{conv['id']}")).json()
    assert state["ended"] is True
    assert any(m["display_name"] == "Deleted user" for m in state["members"])
    items = (await b.get(f"/v1/chat/conversations/{conv['id']}/messages")).json()["items"]
    gone = next(m for m in items if m["sender_name"] == "Deleted user")
    assert gone["body"] is None and gone["deleted"] is True and gone["sender_id"] is None
    assert "soon-deleted" not in json.dumps(items)


async def test_scale_trigger_metric(new_user, staff, monkeypatch) -> None:
    from cookcircle_api.settings import get_settings

    a, b = await friends(new_user)
    await send(a, (await dm(a, b))["id"])
    admin: User = await staff("admin")
    monkeypatch.setattr(get_settings(), "chat_realtime_connection_limit", 1)
    body = (await admin.get("/v1/admin/chat/scale")).json()
    assert body["metric"] == "chat.realtime.estimated_peak_connections"
    assert body["active_members_24h"] >= 2 and body["alert"] is True
    assert (await a.get("/v1/admin/chat/scale")).status_code == 403
    async with scoped_session(a.id) as session:
        with pytest.raises(Exception, match="not allowed"):
            await session.execute(text("select * from app.chat_scale_counts()"))


async def chat_asset(
    owner_sql: Any,
    user: User,
    *,
    visibility: str = "private",
    state: str = "clean",
    purpose: str = "chat",
    csam_checked: bool = True,
    classifier: str = "pass",
) -> str:
    """A processed photo as the media pipeline records it, including its scan facts (D-210)."""
    rows = await owner_sql(
        "insert into app.media_assets (owner_user_id, purpose, storage_key, content_type, visibility, scan_state,"
        " variants) values (:u, :p, :k, 'image/webp', :v, :s, cast(:var as jsonb)) returning id",
        {
            "u": str(user.id),
            "p": purpose,
            "k": f"q/{uuid.uuid4()}",
            "v": visibility,
            "s": state,
            "var": json.dumps(
                {
                    "sizes": {"320": {"width": 320, "height": 240}},
                    "scan": {"csam_checked": csam_checked, "classifier": classifier},
                }
            ),
        },
    )
    return str(rows[0][0])


async def test_chat_reports_reach_the_case_and_csam_ones_are_restricted(new_user, owner_sql, staff) -> None:
    """Admin console (D-220, D-221): chat reports are listed on the case; a CSAM chat report
    restricts it, so no snapshot, details or preview reach staff."""
    a, b = await friends(new_user)
    conv = await dm(a, b)
    plain = (await send(a, conv["id"], "synthetic plain line")).json()["id"]
    flagged = (await send(a, conv["id"], "synthetic flagged line")).json()["id"]
    moderator: User = await staff("trust_safety")
    case_sql = "select id from app.moderation_cases where target_id = :t"

    await b.post(f"/v1/chat/messages/{plain}/report", json={"reason": "spam", "details": "spammy"})
    plain_case = (await owner_sql(case_sql, {"t": plain}))[0][0]
    detail = (await moderator.get(f"/v1/admin/moderation/cases/{plain_case}")).json()
    assert detail["restricted"] is False and detail["evidence"]["chat_snapshot"]["messages"]
    assert [(r["reason"], r["details"]) for r in detail["reports"]] == [("spam", "spammy")]

    await b.post(
        f"/v1/chat/messages/{flagged}/report", json={"reason": "csam", "details": "synthetic detail"}
    )
    case_id = (await owner_sql(case_sql, {"t": flagged}))[0][0]
    response = await moderator.get(f"/v1/admin/moderation/cases/{case_id}")
    body = response.json()
    assert body["restricted"] is True and body["evidence"] == {} and body["target_preview"] is None
    assert [(r["reason"], r["details"]) for r in body["reports"]] == [("csam", None)]
    assert "synthetic" not in response.text
