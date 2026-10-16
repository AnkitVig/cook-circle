"""Pantry on the server: FR-03, E04-T01/T02/T04, T01, T02, T13 (removed member)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import text

from tests.conftest import User
from tests.kitchen import add, count, dec, join_household, lot_of, make_catalog


async def test_unknown_amount_stays_unknown_and_nothing_is_added_implicitly(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    start = (await user.get("/v1/pantry")).json()
    assert start["lots"] == []
    result = await add(user, {"ingredient_id": cat.chickpeas})
    lot = result["items"][0]["lot"]
    assert result["items"][0]["outcome"] == "created"
    assert lot["quantity"] is None and lot["presence_state"] == "unknown_amount"
    assert lot["unit"] == "g" and lot["ingredient"]["slug"].startswith("chickpeas-")
    pantry = (await user.get("/v1/pantry")).json()
    # Staples (salt) are never assumed: only what was sent is in the pantry.
    assert [x["ingredient"]["id"] for x in pantry["lots"]] == [cat.chickpeas]
    assert pantry["pantry_revision"] == start["pantry_revision"] + 1


async def test_use_soon_hint_is_a_heuristic_from_label_date(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    soon = (date.today() + timedelta(days=1)).isoformat()
    later = (date.today() + timedelta(days=30)).isoformat()
    result = await add(
        user,
        {
            "ingredient_id": cat.chickpeas,
            "quantity": "400",
            "label_date": soon,
            "label_date_type": "best_before",
        },
        {"ingredient_id": cat.salt, "quantity": "100", "label_date": later, "label_date_type": "best_before"},
    )
    hints = {i["lot"]["ingredient"]["id"]: i["lot"]["use_soon_hint"] for i in result["items"]}
    assert hints == {cat.chickpeas: True, cat.salt: False}
    assert result["items"][1]["lot"]["ingredient"]["is_staple"] is True


async def test_duplicate_taps_do_not_duplicate_lots_but_new_lot_does(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    first = await add(user, {"ingredient_id": cat.spinach})
    lot_id = first["items"][0]["lot"]["id"]
    # A second tap (new key) returns the same lot unchanged.
    again = await add(user, {"ingredient_id": cat.spinach})
    assert again["items"][0]["outcome"] == "existing" and again["items"][0]["lot"]["id"] == lot_id
    assert again["pantry_revision"] == first["pantry_revision"]
    # Supplying an amount fills in the unknown amount of that same lot.
    filled = await add(user, {"ingredient_id": cat.spinach, "quantity": "300"})
    assert filled["items"][0]["outcome"] == "amount_filled"
    assert dec(filled["items"][0]["lot"]["quantity"]) == Decimal("300")
    # A known amount is not overwritten by a duplicate tap.
    tap = await add(user, {"ingredient_id": cat.spinach, "quantity": "999"})
    assert tap["items"][0]["outcome"] == "existing" and dec(tap["items"][0]["lot"]["quantity"]) == Decimal(
        "300"
    )
    # Two spinach purchases with different dates are separate lots.
    second = await add(
        user,
        {"ingredient_id": cat.spinach, "quantity": "150", "purchased_on": "2026-10-14", "new_lot": True},
    )
    assert second["items"][0]["outcome"] == "created" and second["items"][0]["lot"]["id"] != lot_id
    lots = [x for x in (await user.get("/v1/pantry")).json()["lots"] if x["ingredient"]["id"] == cat.spinach]
    assert len(lots) == 2


async def test_same_idempotency_key_replays_without_new_rows(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    key = str(uuid.uuid4())
    body = {"ingredient_id": cat.spinach, "quantity": "100", "new_lot": True}
    first = await user.post("/v1/pantry/items", json={"items": [body]}, headers={"Idempotency-Key": key})
    retry = await user.post("/v1/pantry/items", json={"items": [body]}, headers={"Idempotency-Key": key})
    assert first.status_code == retry.status_code == 201
    assert first.json() == retry.json()
    assert len((await user.get("/v1/pantry")).json()["lots"]) == 1
    other = await user.post(
        "/v1/pantry/items", json={"items": [{**body, "quantity": "5"}]}, headers={"Idempotency-Key": key}
    )
    assert other.status_code == 422 and other.json()["code"] == "idempotency_key_reused"
    missing = await user.client.post("/v1/pantry/items", json={"items": [body]}, headers=user.headers)
    assert missing.status_code == 400 and missing.json()["code"] == "idempotency_key_required"


async def test_patch_with_stale_version_is_409_with_current_state(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "250"}))["items"][0]["lot"]
    ok = await user.patch(
        f"/v1/pantry/lots/{lot['id']}",
        json={"expected_version": 1, "quantity": "200.125", "location": "fridge"},
    )
    assert ok.status_code == 200, ok.text
    assert dec(ok.json()["quantity"]) == Decimal("200.125") and ok.json()["version"] == 2
    stale = await user.patch(f"/v1/pantry/lots/{lot['id']}", json={"expected_version": 1, "quantity": "1"})
    assert stale.status_code == 409 and stale.json()["code"] == "stale_version"
    assert dec(stale.json()["current"]["quantity"]) == Decimal("200.125")
    # null = "I have this; amount unknown"; the movement has a null delta.
    unknown = await user.patch(f"/v1/pantry/lots/{lot['id']}", json={"expected_version": 2, "quantity": None})
    assert unknown.json()["quantity"] is None and unknown.json()["presence_state"] == "unknown_amount"
    rows = await owner_sql(
        "select kind, quantity_delta, before_quantity, after_quantity from app.inventory_movements"
        " where pantry_lot_id = :l order by created_at",
        {"l": lot["id"]},
    )
    assert [(r[0], r[1]) for r in rows] == [
        ("add", Decimal("250.000")),
        ("edit", Decimal("-49.875")),
        ("edit", None),
    ]


async def test_remove_lot_keeps_an_append_only_movement(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "80"}))["items"][0]["lot"]
    rev = (await user.get("/v1/pantry")).json()["pantry_revision"]
    assert (await user.delete(f"/v1/pantry/lots/{lot['id']}?expected_version=1")).status_code == 204
    after = (await user.get("/v1/pantry")).json()
    assert after["lots"] == [] and after["pantry_revision"] == rev + 1
    rows = await owner_sql(
        "select kind, quantity_delta, pantry_lot_id from app.inventory_movements"
        " where ingredient_id = :i and actor_id = :u order by created_at",
        {"i": cat.spinach, "u": str(user.id)},
    )
    assert [(r[0], r[1], r[2]) for r in rows] == [
        ("add", Decimal("80.000"), None),
        ("remove", Decimal("-80.000"), None),
    ]
    assert (await user.delete(f"/v1/pantry/lots/{lot['id']}")).status_code == 404
    outbox = await count(
        owner_sql,
        "select count(*) from app.outbox_events where topic = 'pantry.changed' and household_id = :h",
        {"h": (await user.get("/v1/household")).json()["id"]},
    )
    assert outbox == 2


async def test_t01_other_household_cannot_see_or_change_lots(new_user, owner_sql) -> None:
    from cookcircle_api.db import scoped_session

    cat = await make_catalog(owner_sql)
    alice: User = await new_user()
    bob: User = await new_user()
    lot = (await add(alice, {"ingredient_id": cat.spinach, "quantity": "200"}))["items"][0]["lot"]
    assert (await bob.get("/v1/pantry")).json()["lots"] == []
    patch = await bob.patch(f"/v1/pantry/lots/{lot['id']}", json={"expected_version": 1, "quantity": "0"})
    assert patch.status_code == 404
    assert (await bob.delete(f"/v1/pantry/lots/{lot['id']}")).status_code == 404
    # RLS, not just the API filter: Bob's own database session cannot see the row at all.
    bob_hh = (await bob.get("/v1/household")).json()["id"]
    async with scoped_session(bob.id, uuid.UUID(bob_hh)) as session:
        seen = (
            await session.execute(
                text("select count(*) from app.pantry_lots where id = :l"), {"l": lot["id"]}
            )
        ).scalar()
        moves = (
            await session.execute(
                text("select count(*) from app.inventory_movements where pantry_lot_id = :l"),
                {"l": lot["id"]},
            )
        ).scalar()
    assert seen == 0 and moves == 0
    assert dec((await lot_of(alice, lot["id"]))["quantity"]) == Decimal("200")


async def test_shared_household_sees_same_pantry_and_removed_member_loses_it(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    owner: User = await new_user()
    member: User = await new_user()
    await join_household(owner, member)
    lot = (await add(member, {"ingredient_id": cat.spinach, "quantity": "120"}))["items"][0]["lot"]
    assert [x["id"] for x in (await owner.get("/v1/pantry")).json()["lots"]] == [lot["id"]]
    assert (await owner.delete(f"/v1/household/members/{member.id}")).status_code == 204
    assert (await member.get("/v1/pantry")).json()["lots"] == []
    patch = await member.patch(f"/v1/pantry/lots/{lot['id']}", json={"expected_version": 1, "quantity": "0"})
    assert patch.status_code == 404
    assert dec((await lot_of(owner, lot["id"]))["quantity"]) == Decimal("120")


async def test_unknown_ingredient_is_rejected(new_user) -> None:
    user: User = await new_user()
    response = await user.post("/v1/pantry/items", json={"items": [{"ingredient_id": str(uuid.uuid4())}]})
    assert response.status_code == 422 and response.json()["code"] == "unknown_ingredient"
