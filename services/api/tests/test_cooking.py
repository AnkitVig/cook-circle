"""Cook confirmation, concurrency, retry and undo: FR-08, E06-T01/T02, T01, T02, T06, T07, T10, T13."""

import asyncio
import uuid
from decimal import Decimal
from typing import Any

from tests.conftest import User
from tests.kitchen import Catalog, add, count, dec, join_household, lot_of, make_catalog, make_impression


async def test_impression_must_belong_to_the_caller(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    alice: User = await new_user()
    bob: User = await new_user()
    alices = await make_impression(owner_sql, alice, cat)
    for impression in (str(uuid.uuid4()), alices):
        response = await cook(bob, cat, impression_id=impression)
        assert response.status_code == 422 and response.json()["code"] == "unknown_impression"
    assert (await cook(alice, cat, impression_id=alices)).status_code == 201


def lines_by_ingredient(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {line["ingredient_id"]: line for line in body["lines"]}


async def cook(user: User, cat: Catalog, servings: str = "2", key: str | None = None, **extra: Any):
    headers = {"Idempotency-Key": key} if key else {}
    return await user.post(
        "/v1/cook-events",
        json={"recipe_version_id": cat.version_id, "servings": servings, **extra},
        headers=headers,
    )


async def household_counts(owner_sql, hid: str) -> tuple[int, int, int]:
    p = {"h": hid}
    return (
        await count(owner_sql, "select count(*) from app.cook_events where household_id = :h", p),
        await count(owner_sql, "select count(*) from app.inventory_movements where household_id = :h", p),
        await count(owner_sql, "select count(*) from app.outbox_events where household_id = :h", p),
    )


async def test_preview_outcomes_and_writes_nothing(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    hid = (await user.get("/v1/household")).json()["id"]
    await add(user, {"ingredient_id": cat.spinach, "quantity": "500"}, {"ingredient_id": cat.chickpeas})
    before = await household_counts(owner_sql, hid)
    response = await user.post("/v1/cook-events/preview", json={"recipe_id": cat.recipe_id, "servings": "3"})
    assert response.status_code == 200, response.text
    lines = lines_by_ingredient(response.json())
    assert lines[cat.spinach]["outcome"] == "deducted"
    assert dec(lines[cat.spinach]["needed"]) == Decimal("300")
    assert dec(lines[cat.spinach]["after"]) == Decimal("200")
    assert lines[cat.chickpeas]["outcome"] == "verify_remaining"  # unknown amount: never "have"
    assert lines[cat.salt]["outcome"] == "not_in_pantry"  # staples are not assumed
    assert await household_counts(owner_sql, hid) == before


async def test_t06_unit_mismatch_is_verify_remaining_never_a_guess(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.chickpeas, "quantity": "2", "unit": "cup"}))["items"][0][
        "lot"
    ]
    created = await cook(user, cat)
    assert created.status_code == 201, created.text
    line = lines_by_ingredient(created.json())[cat.chickpeas]
    assert line["outcome"] == "verify_remaining" and line["lots"] == []
    after = await lot_of(user, lot["id"])
    assert dec(after["quantity"]) == Decimal("2") and after["unit"] == "cup" and after["version"] == 1


async def test_unknown_stays_unknown_and_known_is_deducted_exactly(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    added = await add(
        user, {"ingredient_id": cat.spinach, "quantity": "500.5"}, {"ingredient_id": cat.chickpeas}
    )
    spinach_lot, chickpea_lot = (i["lot"]["id"] for i in added["items"])
    rev = added["pantry_revision"]
    created = await cook(user, cat, servings="3", used={cat.spinach: "123.456"})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["pantry_revision"] == rev + 1 and body["status"] == "confirmed"
    assert dec(body["portions_remaining"]) == Decimal("3")
    spinach = await lot_of(user, spinach_lot)
    assert dec(spinach["quantity"]) == Decimal("377.044")  # 500.5 - 123.456, exact Decimal
    chick = await lot_of(user, chickpea_lot)
    assert chick["quantity"] is None and chick["presence_state"] == "unknown_amount"
    usage = await owner_sql(
        "select ingredient_id, outcome, actual_amount from app.cook_ingredient_usage where cook_event_id = :c",
        {"c": body["cook_event_id"]},
    )
    outcomes = {str(r[0]): (r[1], r[2]) for r in usage}
    assert outcomes[cat.spinach] == ("deducted", Decimal("123.456"))
    assert outcomes[cat.chickpeas][0] == "verify_remaining"
    assert outcomes[cat.salt][0] == "not_in_pantry"
    snapshot = (
        await owner_sql(
            "select nutrition_snapshot from app.cook_events where id = :c", {"c": body["cook_event_id"]}
        )
    )[0][0]
    assert (
        snapshot["nutrients"]["energy_kcal"]["value"] == "512.38" and snapshot["nutrients"]["fibre_g"] is None
    )


async def test_draws_from_several_lots_oldest_label_date_first(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    newer = await add(user, {"ingredient_id": cat.spinach, "quantity": "150", "label_date": "2026-12-01"})
    older = await add(
        user, {"ingredient_id": cat.spinach, "quantity": "100", "label_date": "2026-10-20", "new_lot": True}
    )
    created = await cook(user, cat)  # needs 200 g
    assert created.status_code == 201, created.text
    assert dec((await lot_of(user, older["items"][0]["lot"]["id"]))["quantity"]) == Decimal("0")
    assert (await lot_of(user, older["items"][0]["lot"]["id"]))["presence_state"] == "empty"
    assert dec((await lot_of(user, newer["items"][0]["lot"]["id"]))["quantity"]) == Decimal("50")


async def test_insufficient_is_409_and_writes_nothing_unless_accepted(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    hid = (await user.get("/v1/household")).json()["id"]
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "120"}))["items"][0]["lot"]
    before = await household_counts(owner_sql, hid)
    key = str(uuid.uuid4())
    refused = await cook(user, cat, key=key)
    assert refused.status_code == 409 and refused.json()["code"] == "insufficient_stock"
    plan = lines_by_ingredient(refused.json()["plan"])
    assert plan[cat.spinach]["outcome"] == "insufficient" and dec(plan[cat.spinach]["before"]) == Decimal(
        "120"
    )
    assert await household_counts(owner_sql, hid) == before
    assert dec((await lot_of(user, lot["id"]))["quantity"]) == Decimal("120")
    # The key was not consumed by the failed attempt, so the user can confirm with accept_shortfall.
    accepted = await cook(user, cat, key=str(uuid.uuid4()), accept_shortfall=True)
    assert accepted.status_code == 201, accepted.text
    after = await lot_of(user, lot["id"])
    assert dec(after["quantity"]) == Decimal("0") and after["presence_state"] == "empty"


async def test_t07_two_concurrent_cooks_cannot_take_the_same_last_200g(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    owner: User = await new_user()
    member: User = await new_user()
    await join_household(owner, member)
    hid = (await owner.get("/v1/household")).json()["id"]
    lot = (await add(owner, {"ingredient_id": cat.spinach, "quantity": "200"}))["items"][0]["lot"]
    a, b = await asyncio.gather(cook(owner, cat), cook(member, cat))
    assert sorted([a.status_code, b.status_code]) == [201, 409], (a.text, b.text)
    loser = a if a.status_code == 409 else b
    assert loser.json()["code"] == "insufficient_stock"
    assert dec((await lot_of(owner, lot["id"]))["quantity"]) == Decimal("0")
    cooks = await count(owner_sql, "select count(*) from app.cook_events where household_id = :h", {"h": hid})
    deductions = await count(
        owner_sql,
        "select count(*) from app.inventory_movements where household_id = :h and kind = 'cook'",
        {"h": hid},
    )
    assert cooks == 1 and deductions == 1


async def test_t07_concurrent_cooks_accepting_shortfall_never_go_negative(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    owner: User = await new_user()
    member: User = await new_user()
    await join_household(owner, member)
    lot = (await add(owner, {"ingredient_id": cat.spinach, "quantity": "200"}))["items"][0]["lot"]
    a, b = await asyncio.gather(
        cook(owner, cat, accept_shortfall=True), cook(member, cat, accept_shortfall=True)
    )
    assert a.status_code == b.status_code == 201, (a.text, b.text)
    outcomes = sorted(lines_by_ingredient(r.json())[cat.spinach]["outcome"] for r in (a, b))
    assert outcomes == ["deducted", "insufficient"]
    rows = await owner_sql(
        "select sum(quantity_delta), min(after_quantity) from app.inventory_movements"
        " where pantry_lot_id = :l and kind = 'cook'",
        {"l": lot["id"]},
    )
    assert rows[0][0] == Decimal("-200.000") and rows[0][1] == Decimal("0.000")
    assert dec((await lot_of(owner, lot["id"]))["quantity"]) == Decimal("0")


async def test_t10_retry_with_same_key_returns_identical_result_and_writes_nothing(
    new_user, owner_sql
) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    hid = (await user.get("/v1/household")).json()["id"]
    await add(user, {"ingredient_id": cat.spinach, "quantity": "1000"})
    key = str(uuid.uuid4())
    first = await cook(user, cat, key=key)
    assert first.status_code == 201
    after_first = await household_counts(owner_sql, hid)
    retry = await cook(user, cat, key=key)
    assert retry.status_code == 201 and retry.json() == first.json()
    assert await household_counts(owner_sql, hid) == after_first
    # Concurrent duplicates of a new request also collapse to one cook.
    key2 = str(uuid.uuid4())
    x, y = await asyncio.gather(cook(user, cat, key=key2), cook(user, cat, key=key2))
    assert x.status_code == y.status_code == 201 and x.json() == y.json()
    cooks = await count(owner_sql, "select count(*) from app.cook_events where household_id = :h", {"h": hid})
    assert cooks == 2
    reused = await cook(user, cat, servings="4", key=key)
    assert reused.status_code == 422 and reused.json()["code"] == "idempotency_key_reused"


async def test_cook_confirmed_event_carries_ids_but_no_nutrition(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    impression = await make_impression(owner_sql, user, cat)
    created = (await cook(user, cat, impression_id=impression)).json()
    rows = await owner_sql(
        "select payload from app.outbox_events where topic = 'cook.confirmed'"
        " and payload->>'cook_event_id' = :c",
        {"c": created["cook_event_id"]},
    )
    assert len(rows) == 1
    payload = rows[0][0]
    assert set(payload) == {
        "cook_event_id",
        "recipe_id",
        "recipe_version_id",
        "household_id",
        "actor_id",
        "impression_id",
    }
    assert payload["impression_id"] == impression and payload["actor_id"] == str(user.id)


async def test_undo_restores_with_compensating_movements_once(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "350"}))["items"][0]["lot"]
    created = (await cook(user, cat)).json()
    assert dec((await lot_of(user, lot["id"]))["quantity"]) == Decimal("150")
    key = str(uuid.uuid4())
    undo_url = f"/v1/cook-events/{created['cook_event_id']}/undo"
    undone = await user.post(undo_url, headers={"Idempotency-Key": key})
    assert undone.status_code == 200, undone.text
    body = undone.json()
    assert body["status"] == "undone" and body["dependent_intake_entries"] == 0
    assert [(r["lot_id"], dec(r["amount"]), r["recreated"]) for r in body["restored"]] == [
        (lot["id"], Decimal("200"), False)
    ]
    assert dec((await lot_of(user, lot["id"]))["quantity"]) == Decimal("350")
    moves = await owner_sql(
        "select kind, quantity_delta, reverses_id is not null from app.inventory_movements"
        " where pantry_lot_id = :l order by created_at",
        {"l": lot["id"]},
    )
    assert [tuple(m) for m in moves] == [
        ("add", Decimal("350.000"), False),
        ("cook", Decimal("-200.000"), False),
        ("undo", Decimal("200.000"), True),
    ]
    replay = await user.post(undo_url, headers={"Idempotency-Key": key})
    assert replay.status_code == 200 and replay.json() == body
    again = await user.post(undo_url)
    assert again.status_code == 409 and again.json()["code"] == "already_undone"
    assert dec((await lot_of(user, lot["id"]))["quantity"]) == Decimal("350")
    history = (await user.get("/v1/cook-events")).json()
    assert history[0]["id"] == created["cook_event_id"] and history[0]["status"] == "undone"


async def test_undo_recreates_a_lot_removed_after_cooking(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "200"}))["items"][0]["lot"]
    created = (await cook(user, cat)).json()
    assert (await user.delete(f"/v1/pantry/lots/{lot['id']}")).status_code == 204
    undone = (await user.post(f"/v1/cook-events/{created['cook_event_id']}/undo")).json()
    assert len(undone["restored"]) == 1 and undone["restored"][0]["recreated"] is True
    lots = (await user.get("/v1/pantry")).json()["lots"]
    assert [(x["ingredient"]["id"], dec(x["quantity"])) for x in lots] == [(cat.spinach, Decimal("200"))]


async def test_t01_other_household_cannot_cook_with_or_undo_your_stock(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    alice: User = await new_user()
    bob: User = await new_user()
    lot = (await add(alice, {"ingredient_id": cat.spinach, "quantity": "200"}))["items"][0]["lot"]
    created = (await cook(alice, cat)).json()
    # Bob's cook only ever sees Bob's (empty) pantry.
    bobs = await cook(bob, cat)
    assert bobs.status_code == 201
    assert lines_by_ingredient(bobs.json())[cat.spinach]["outcome"] == "not_in_pantry"
    assert (await bob.post(f"/v1/cook-events/{created['cook_event_id']}/undo")).status_code == 404
    assert [c["id"] for c in (await bob.get("/v1/cook-events")).json()] == [bobs.json()["cook_event_id"]]
    assert dec((await lot_of(alice, lot["id"]))["quantity"]) == Decimal("0")


async def test_t13_removed_member_can_no_longer_cook_household_stock(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    owner: User = await new_user()
    member: User = await new_user()
    await join_household(owner, member)
    await owner.patch("/v1/me/profile", json={"display_name": "Asha"})
    lot = (await add(owner, {"ingredient_id": cat.spinach, "quantity": "500"}))["items"][0]["lot"]
    shared = (await cook(member, cat)).json()
    history = (await owner.get("/v1/cook-events")).json()
    assert history[0]["id"] == shared["cook_event_id"] and history[0]["title"] == "Chana saag"
    assert (await owner.delete(f"/v1/household/members/{member.id}")).status_code == 204
    after = await cook(member, cat)
    assert lines_by_ingredient(after.json())[cat.spinach]["outcome"] == "not_in_pantry"
    assert (await member.post(f"/v1/cook-events/{shared['cook_event_id']}/undo")).status_code == 404
    assert dec((await lot_of(owner, lot["id"]))["quantity"]) == Decimal("300")


async def test_used_must_reference_recipe_ingredients(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    response = await cook(user, cat, used={str(uuid.uuid4()): "10"})
    assert response.status_code == 422 and response.json()["code"] == "unknown_ingredient"
    both = await user.post(
        "/v1/cook-events/preview",
        json={"recipe_id": cat.recipe_id, "recipe_version_id": cat.version_id, "servings": "1"},
    )
    assert both.status_code == 422
