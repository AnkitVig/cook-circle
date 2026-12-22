"""Chat privacy-review fixes (D-210..D-219): one regression test per finding."""

import json
import uuid
from typing import Any

import pytest
from sqlalchemy import text

from cookcircle_api.db import scoped_session, worker_session
from cookcircle_api.worker import drain
from tests.conftest import User
from tests.social_helpers import follow, member, set_switches
from tests.test_chat import chat_asset, dm, friends, handle_of, send

SWITCHES = ("social.enabled", "chat.enabled", "chat.attachments.enabled")


@pytest.fixture(autouse=True)
async def chat_on(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True, SWITCHES)
    yield
    await set_switches(owner_sql, False, SWITCHES)


@pytest.fixture
def local_storage(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    from cookcircle_api.settings import get_settings

    monkeypatch.setattr(get_settings(), "model_dir", str(tmp_path / "models"))


async def as_user(user: User, sql: str, params: dict[str, Any]) -> Any:
    async with scoped_session(user.id) as session:
        return await session.execute(text(sql), params)


async def group_of(host: User, host_h: str, n: int) -> tuple[list[User], str]:
    pals = []
    for _ in range(n):
        pal, pal_h = await member(new_user_ref[0])
        await follow(host, pal_h)
        await follow(pal, host_h)
        pals.append(pal)
    created = await host.post(
        "/v1/chat/conversations", json={"kind": "group", "member_ids": [str(p.id) for p in pals]}
    )
    assert created.status_code == 201, created.text
    return pals, str(created.json()["id"])


new_user_ref: list[Any] = []


@pytest.fixture(autouse=True)
def remember_factory(new_user: Any) -> None:
    new_user_ref[:] = [new_user]


async def broadcasts(owner_sql: Any, message_id: str) -> list[str]:
    rows = await owner_sql(
        "select payload->>'event' from app.jobs where kind = 'chat.broadcast'"
        " and payload->'data'->>'message_id' = :m order by created_at",
        {"m": message_id},
    )
    return [r[0] for r in rows]


async def test_d210_only_really_scanned_chat_photos_can_be_shared(new_user, owner_sql) -> None:
    a, b = await friends(new_user)
    conv = await dm(a, b)
    for kwargs in (
        {"purpose": "receipt"},
        {"csam_checked": False},  # "clean" only because no CSAM provider is configured
        {"classifier": "review"},
        {"state": "published", "visibility": "public"},
    ):
        bad = await chat_asset(owner_sql, a, **kwargs)
        response = await send(a, conv["id"], "pic", media_id=bad)
        assert response.status_code == 422, kwargs
    # Even if such a row were attached directly, members can't fetch it.
    sneaky = await chat_asset(owner_sql, a, csam_checked=False)
    mid = (await send(a, conv["id"], "text")).json()["id"]
    await owner_sql("update app.messages set media_asset_id = :m where id = :i", {"m": sneaky, "i": mid})
    assert (await b.get(f"/v1/chat/messages/{mid}/attachment/320")).status_code == 404


async def test_d211_push_preview_rechecks_membership_end_and_blocks(new_user) -> None:
    from cookcircle_api.notifications.inbox import _message_preview

    host, host_h = await member(new_user)
    pals, cid = await group_of(host, host_h, 2)
    mid = (await send(host, cid, "group secret")).json()["id"]
    async with worker_session() as session:
        assert await _message_preview(session, f"message:{mid}", pals[0].id) == "group secret"
    await pals[0].post(f"/v1/chat/conversations/{cid}/leave")
    await pals[1].put(f"/v1/blocks/{host_h}")
    async with worker_session() as session:
        assert await _message_preview(session, f"message:{mid}", pals[0].id) is None  # left
        assert await _message_preview(session, f"message:{mid}", pals[1].id) is None  # blocked
    a, b = await friends(new_user)
    conv = await dm(a, b)
    dm_mid = (await send(a, conv["id"], "dm secret")).json()["id"]
    await b.put(f"/v1/blocks/{await handle_of(a)}")  # ends the DM
    async with worker_session() as session:
        assert await _message_preview(session, f"message:{dm_mid}", b.id) is None


async def test_d215_conversation_idempotency_stores_only_the_id(new_user, owner_sql) -> None:
    a, b = await friends(new_user)
    key = f"conv-{uuid.uuid4()}"
    body = {"kind": "direct", "member_ids": [str(b.id)]}
    first = await a.post("/v1/chat/conversations", json=body, headers={"Idempotency-Key": key})
    await send(a, first.json()["id"], "preview text")
    replay = await a.post("/v1/chat/conversations", json=body, headers={"Idempotency-Key": key})
    assert replay.headers.get("Idempotent-Replay") == "true"
    assert replay.json()["last_message"]["preview"] == "preview text"  # rebuilt, not stored
    stored = await owner_sql("select response_body from app.idempotency_keys where key = :k", {"k": key})
    assert stored[0][0] == {"id": first.json()["id"]}


async def test_d213_groups_never_hold_a_blocked_pair_and_hide_blocked_senders(new_user) -> None:
    host, host_h = await member(new_user)
    x, x_h = await member(new_user)
    y, y_h = await member(new_user)
    for pal, pal_h in ((x, x_h), (y, y_h)):
        await follow(host, pal_h)
        await follow(pal, host_h)
    await x.put(f"/v1/blocks/{y_h}")
    refused = await host.post(
        "/v1/chat/conversations", json={"kind": "group", "member_ids": [str(x.id), str(y.id)]}
    )
    assert refused.status_code == 403
    # A block made after the group exists hides each side's messages from the other.
    await x.delete(f"/v1/blocks/{y_h}")
    created = await host.post(
        "/v1/chat/conversations", json={"kind": "group", "member_ids": [str(x.id), str(y.id)]}
    )
    cid = created.json()["id"]
    await send(x, cid, "from x")
    await y.put(f"/v1/blocks/{x_h}")
    seen_by_y = [m["body"] for m in (await y.get(f"/v1/chat/conversations/{cid}/messages")).json()["items"]]
    seen_by_host = [
        m["body"] for m in (await host.get(f"/v1/chat/conversations/{cid}/messages")).json()["items"]
    ]
    assert "from x" not in seen_by_y and "from x" in seen_by_host


async def test_d216_edit_needs_can_send_and_ended_dm_sends_no_read_receipts(new_user, owner_sql) -> None:
    a, b = await friends(new_user)
    conv = await dm(a, b)
    mid = (await send(a, conv["id"], "before block")).json()["id"]
    await b.put(f"/v1/blocks/{await handle_of(a)}")
    refused = await a.patch(f"/v1/chat/messages/{mid}", json={"body": "after block"})
    assert refused.status_code == 403
    with pytest.raises(Exception, match=r"row-level security|not allowed"):
        await as_user(a, "update app.messages set body = 'sneaky' where id = :m", {"m": mid})
    assert (await a.delete(f"/v1/chat/messages/{mid}")).status_code == 204  # delete stays allowed
    reply = (await owner_sql("select id from app.messages where conversation_id = :c", {"c": conv["id"]}))[0][
        0
    ]
    await a.post(f"/v1/chat/conversations/{conv['id']}/read", json={"message_id": str(reply)})
    assert "read" not in [
        r[0]
        for r in await owner_sql(
            "select payload->>'event' from app.jobs where kind = 'chat.broadcast' and payload->>'conversation_id' = :c",
            {"c": conv["id"]},
        )
    ]


async def test_d212_attachments_are_purged_on_delete_removal_and_retention(
    new_user, owner_sql, staff, local_storage
) -> None:
    from cookcircle_api.chat.jobs import retention

    a, b = await friends(new_user)
    conv = await dm(a, b)

    async def attached() -> tuple[str, str]:
        asset = await chat_asset(owner_sql, a)
        mid = (await send(a, conv["id"], "photo", media_id=asset)).json()["id"]
        return asset, mid

    async def exists(asset: str) -> bool:
        return bool(
            (await owner_sql("select count(*) from app.media_assets where id = :a", {"a": asset}))[0][0]
        )

    deleted_asset, deleted_mid = await attached()
    await a.delete(f"/v1/chat/messages/{deleted_mid}")
    assert not await exists(deleted_asset)

    removed_asset, removed_mid = await attached()
    await b.post(f"/v1/chat/messages/{removed_mid}/report", json={"reason": "spam"})
    case = (await owner_sql("select id from app.moderation_cases where target_id = :t", {"t": removed_mid}))[
        0
    ][0]
    moderator: User = await staff("trust_safety")
    assert (
        await moderator.post(f"/v1/admin/moderation/cases/{case}/actions", json={"action": "remove"})
    ).status_code == 200
    assert not await exists(removed_asset)
    assert "message.deleted" in await broadcasts(owner_sql, removed_mid)  # D-218: removals reach clients

    expired_asset, expired_mid = await attached()
    await owner_sql(
        "update app.messages set created_at = now() - interval '13 months' where id = :m", {"m": expired_mid}
    )
    async with worker_session() as session:
        await retention(session, {})
    assert not await exists(expired_asset)
    purges = await owner_sql(
        "select count(*) from app.jobs where kind = 'media.purge_objects' and status = 'pending'"
    )
    assert purges[0][0] >= 3


async def test_d214_urgent_reports_hide_without_wiping_and_preserve_csam_evidence(
    new_user, owner_sql, staff, local_storage
) -> None:
    from cookcircle_api import storage
    from cookcircle_api.media.service import evidence_prefix, private_key
    from cookcircle_api.settings import get_settings

    a, b = await friends(new_user)
    conv = await dm(a, b)
    asset = await chat_asset(owner_sql, a)
    await storage.put(
        get_settings().storage_private_bucket, private_key(a.id, uuid.UUID(asset), 320), b"img", "image/webp"
    )
    mid = (await send(a, conv["id"], "bad photo", media_id=asset)).json()["id"]
    assert (await b.post(f"/v1/chat/messages/{mid}/report", json={"reason": "csam"})).status_code == 201
    case = await owner_sql("select id, evidence from app.moderation_cases where target_id = :t", {"t": mid})
    reported = next(m for m in case[0][1]["chat_snapshot"]["messages"] if m["reported"])
    assert reported["media_asset_id"] == asset
    await drain()
    row = await owner_sql(
        "select body, media_asset_id, hidden_at, deleted_at from app.messages where id = :m", {"m": mid}
    )
    assert (
        row[0][0] == "bad photo" and str(row[0][1]) == asset and row[0][2] is not None and row[0][3] is None
    )
    for who in (a, b):
        ids = [
            m["id"] for m in (await who.get(f"/v1/chat/conversations/{conv['id']}/messages")).json()["items"]
        ]
        assert mid not in ids
    state = await owner_sql("select scan_state from app.media_assets where id = :a", {"a": asset})
    assert state[0][0] == "blocked"
    evidence = await storage.get(
        get_settings().storage_restricted_bucket, f"{evidence_prefix(uuid.UUID(asset))}/reported_320.webp"
    )
    assert evidence == b"img"
    obligation = await owner_sql(
        "select count(*) from app.jobs where kind = 'trust_safety.csam_report_required' and dedupe_key = :d",
        {"d": f"csam_report:{asset}"},
    )
    assert obligation[0][0] == 1
    # A human decision clears content; evidence (the blocked asset) is never purged.
    moderator: User = await staff("trust_safety")
    await moderator.post(f"/v1/admin/moderation/cases/{case[0][0]}/actions", json={"action": "remove"})
    after = await owner_sql("select body, deleted_at from app.messages where id = :m", {"m": mid})
    assert after[0][0] is None and after[0][1] is not None
    assert (await owner_sql("select count(*) from app.media_assets where id = :a", {"a": asset}))[0][0] == 1


async def test_d214_staff_can_restore_a_hidden_message(new_user, owner_sql, staff) -> None:
    a, b = await friends(new_user)
    conv = await dm(a, b)
    mid = (await send(a, conv["id"], "maybe harmful")).json()["id"]
    await b.post(f"/v1/chat/messages/{mid}/report", json={"reason": "self_harm"})
    await drain()
    assert mid not in [
        m["id"] for m in (await b.get(f"/v1/chat/conversations/{conv['id']}/messages")).json()["items"]
    ]
    case = (await owner_sql("select id from app.moderation_cases where target_id = :t", {"t": mid}))[0][0]
    moderator: User = await staff("trust_safety")
    assert (
        await moderator.post(f"/v1/admin/moderation/cases/{case}/actions", json={"action": "restore"})
    ).status_code == 200
    assert mid in [
        m["id"] for m in (await b.get(f"/v1/chat/conversations/{conv['id']}/messages")).json()["items"]
    ]


async def test_d217_members_and_conversations_change_only_permitted_columns(new_user) -> None:
    a, b = await friends(new_user)
    conv = await dm(a, b)
    cid = conv["id"]
    for sql in (
        "update app.conversation_members set role = 'owner' where conversation_id = :c and user_id = :u",
        "update app.conversation_members set joined_at = now() - interval '1 day' where conversation_id = :c and user_id = :u",
        "update app.conversations set ended_at = now() where id = :c and cast(:u as text) is not null",
        "update app.conversations set title = 'renamed' where id = :c and cast(:u as text) is not null",
        "update app.conversations set direct_key = 'x' where id = :c and cast(:u as text) is not null",
    ):
        with pytest.raises(Exception, match="not allowed"):
            await as_user(b, sql, {"c": cid, "u": str(b.id)})
    await as_user(
        b,
        "update app.conversation_members set muted = true where conversation_id = :c and user_id = :u",
        {"c": cid, "u": str(b.id)},
    )
    host, host_h = await member(new_user)
    pals, gid = await group_of(host, host_h, 1)
    await as_user(host, "update app.conversations set title = 'Dal club' where id = :c", {"c": gid})
    await pals[0].post(f"/v1/chat/conversations/{gid}/leave")
    with pytest.raises(Exception, match="not allowed"):
        await as_user(
            pals[0],
            "update app.conversation_members set left_at = null where conversation_id = :c and user_id = :u",
            {"c": gid, "u": str(pals[0].id)},
        )


async def test_d219_member_inserts_follow_group_and_dm_rules(new_user, owner_sql) -> None:
    host, host_h = await member(new_user)
    _, gid = await group_of(host, host_h, 1)
    stranger, _ = await member(new_user)
    insert = "insert into app.conversation_members (conversation_id, user_id) values (:c, :u)"
    with pytest.raises(Exception, match="row-level security"):
        await as_user(host, insert, {"c": gid, "u": str(stranger.id)})
    a, b = await friends(new_user)
    conv = await dm(a, b)
    c, c_h = await member(new_user)
    await follow(a, c_h)
    await follow(c, await handle_of(a))
    with pytest.raises(Exception, match="row-level security"):
        await as_user(a, insert, {"c": conv["id"], "u": str(c.id)})  # a DM holds exactly two
    # A creator who left can't add people back in.
    newcomer, newcomer_h = await member(new_user)
    await follow(host, newcomer_h)
    await follow(newcomer, host_h)
    await host.post(f"/v1/chat/conversations/{gid}/leave")
    with pytest.raises(Exception, match="row-level security"):
        await as_user(host, insert, {"c": gid, "u": str(newcomer.id)})
    # Mutual follows require active accounts.
    other, other_h = await member(new_user)
    await follow(host, other_h)
    await follow(other, host_h)
    await owner_sql("update app.profiles set status = 'suspended' where id = :u", {"u": str(other.id)})
    refused = await host.post("/v1/chat/conversations", json={"kind": "group", "member_ids": [str(other.id)]})
    assert refused.status_code == 403


async def test_d218_scale_counts_admin_or_worker_only_and_staff_never_preview_messages(new_user) -> None:
    from cookcircle_api.moderation.service import TARGET_SQL

    assert "message" not in TARGET_SQL
    async with worker_session() as session:
        row = (await session.execute(text("select * from app.chat_scale_counts()"))).one()
        assert row.active_members_24h >= 0
    async with scoped_session(None) as session:
        with pytest.raises(Exception, match="not allowed"):
            await session.execute(text("select * from app.chat_scale_counts()"))


async def test_post_schema_is_typed_for_the_generated_client(client) -> None:
    schema = (await client.get("/openapi.json")).json()
    post = schema["components"]["schemas"]["PostOut"]
    assert {"id", "author", "counts", "macros"} <= set(post["properties"])
    feed = schema["components"]["schemas"]["FeedOut"]
    assert feed["properties"]["items"]["items"] == {"$ref": "#/components/schemas/PostOut"}
    assert json.dumps(post).count("additionalProperties") == 0
