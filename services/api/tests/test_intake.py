"""Private intake: FR-09, E06-T03/T04/T05, T01, T08, T09, T14 (local date), T49."""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from tests.conftest import User
from tests.kitchen import Catalog, add, count, dec, join_household, lot_of, make_catalog


async def test_t01_other_household_cannot_log_or_shift_your_batch(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    alice: User = await new_user()
    bob: User = await new_user()
    batch = await cook_batch(alice, cat)
    cook_id = batch["cook_event_id"]
    stolen = await log(bob, {"kind": "cook_portion", "cook_event_id": cook_id, "portions": "1"})
    assert stolen.status_code == 404
    mine = (await log(alice, {"kind": "cook_portion", "cook_event_id": cook_id, "portions": "1"})).json()
    assert (await bob.patch(f"/v1/intake/{mine['id']}", json={"portions": "3"})).status_code == 404
    remaining = await owner_sql(
        "select portions_remaining from app.cook_events where id = :c", {"c": cook_id}
    )
    assert remaining[0][0] == Decimal("3.00")


async def test_intake_replay_rebuilds_from_the_row_and_stores_no_diary_data(new_user, owner_sql) -> None:
    user: User = await new_user()
    key = str(uuid.uuid4())
    body = {"kind": "manual", "label": "Secret snack", "kcal": "987.65"}
    first = await log(user, body, key=key)
    stored = await owner_sql(
        "select response_body::text from app.idempotency_keys where user_id = :u and key = :k",
        {"u": str(user.id), "k": key},
    )
    assert "Secret snack" not in stored[0][0] and "987.65" not in stored[0][0]
    assert (await log(user, body, key=key)).json() == first.json()


async def cook_batch(user: User, cat: Catalog, servings: str = "4") -> dict[str, Any]:
    response = await user.post(
        "/v1/cook-events",
        json={"recipe_version_id": cat.version_id, "servings": servings, "accept_shortfall": True},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def log(user: User, body: dict[str, Any], key: str | None = None):
    headers = {"Idempotency-Key": key} if key else {}
    return await user.post("/v1/intake", json=body, headers=headers)


def value(entry: dict[str, Any], code: str) -> Decimal | None:
    item = entry["nutrition"]["nutrients"].get(code)
    return None if item is None else Decimal(item["value"])


async def test_t08_half_portion_of_four_serving_batch_logs_exactly_half_and_never_touches_pantry(
    new_user, owner_sql
) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "1000"}))["items"][0]["lot"]
    batch = await cook_batch(user, cat)
    pantry_before = (await user.get("/v1/pantry")).json()
    response = await log(
        user, {"kind": "cook_portion", "cook_event_id": batch["cook_event_id"], "portions": "0.5"}
    )
    assert response.status_code == 201, response.text
    entry = response.json()
    assert entry["kind"] == "cook_portion" and dec(entry["quantity"]) == Decimal("0.5")
    assert value(entry, "energy_kcal") == Decimal("256.19")  # 512.38 x 0.5, exact
    assert value(entry, "protein_g") == Decimal("14.205")
    assert value(entry, "fibre_g") is None  # unknown stays unknown
    assert entry["nutrition"]["status"] == "complete" and "fibre_g" in entry["nutrition"]["missing"]
    # Eating consumes the batch, never raw stock again (constitution I).
    assert (await user.get("/v1/pantry")).json() == pantry_before
    assert dec((await lot_of(user, lot["id"]))["quantity"]) == Decimal("600")
    history = (await user.get("/v1/cook-events")).json()
    assert dec(history[0]["portions_remaining"]) == Decimal("3.5")


async def test_t08_household_cook_logged_once_and_only_by_explicit_choice(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    owner: User = await new_user()
    member: User = await new_user()
    await join_household(owner, member)
    batch = await cook_batch(owner, cat)
    cook_id = batch["cook_event_id"]
    # Cooking is not eating: nobody has a diary entry until they log one.
    assert (await owner.get("/v1/me/intake")).json() == []
    assert (await member.get("/v1/me/intake")).json() == []
    assert (
        await log(owner, {"kind": "cook_portion", "cook_event_id": cook_id, "portions": "1"})
    ).status_code == 201
    assert (
        await log(member, {"kind": "cook_portion", "cook_event_id": cook_id, "portions": "1"})
    ).status_code == 201
    later = await log(member, {"kind": "cook_portion", "cook_event_id": cook_id, "portions": "1.5"})
    assert later.status_code == 201
    too_much = await log(owner, {"kind": "cook_portion", "cook_event_id": cook_id, "portions": "1"})
    assert too_much.status_code == 409 and too_much.json()["code"] == "portion_exceeds_batch"
    assert dec(too_much.json()["portions_remaining"]) == Decimal("0.5")
    assert len((await member.get("/v1/me/intake")).json()) == 2
    assert len((await owner.get("/v1/me/intake")).json()) == 1
    cooks = await count(owner_sql, "select count(*) from app.cook_events where id = :c", {"c": cook_id})
    assert cooks == 1


async def test_t01_another_member_cannot_read_or_change_my_intake(new_user, owner_sql) -> None:
    from cookcircle_api.db import scoped_session

    owner: User = await new_user()
    member: User = await new_user()
    await join_household(owner, member)
    entry = (await log(owner, {"kind": "manual", "label": "Apple", "kcal": "95"})).json()
    assert (await member.get("/v1/me/intake")).json() == []
    assert (await member.get("/v1/me/intake/summary")).json()["entries"] == 0
    assert (await member.patch(f"/v1/intake/{entry['id']}", json={"label": "x"})).status_code == 404
    assert (await member.delete(f"/v1/intake/{entry['id']}")).status_code == 404
    hid = uuid.UUID((await member.get("/v1/household")).json()["id"])
    async with scoped_session(member.id, hid) as session:
        rows = (
            await session.execute(
                text("select count(*) from app.intake_entries where id = :e"), {"e": entry["id"]}
            )
        ).scalar()
    assert rows == 0
    assert (await owner.get("/v1/me/intake")).json()[0]["label"] == "Apple"


async def test_t09_manual_entry_keeps_missing_nutrients_null_and_leaves_pantry_alone(
    new_user, owner_sql
) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    await add(user, {"ingredient_id": cat.spinach, "quantity": "100"})
    before = (await user.get("/v1/pantry")).json()
    response = await log(user, {"kind": "manual", "label": "Granola bar", "kcal": "190", "protein_g": "4"})
    assert response.status_code == 201
    entry = response.json()
    assert value(entry, "energy_kcal") == Decimal("190") and value(entry, "fat_g") is None
    assert entry["nutrition"]["status"] == "partial"
    assert (await user.get("/v1/pantry")).json() == before


async def test_t49_partial_day_totals_exclude_missing_values_and_count_them(new_user) -> None:
    user: User = await new_user()
    day = "2026-10-15"
    full = {
        "kind": "manual",
        "label": "Lunch",
        "kcal": "600",
        "protein_g": "30",
        "carb_g": "70",
        "fat_g": "20.5",
    }
    no_fat = {"kind": "manual", "label": "Smoothie", "kcal": "250", "protein_g": "10", "carb_g": "40"}
    for body in (full, no_fat):
        assert (await log(user, {**body, "local_date": day})).status_code == 201
    other_day = await log(user, {**full, "local_date": "2026-10-14"})
    assert other_day.status_code == 201
    summary = (await user.get(f"/v1/me/intake/summary?date={day}")).json()
    assert summary["basis"] == "logged_food" and summary["entries"] == 2 and summary["is_partial"] is True
    fat = summary["nutrients"]["fat_g"]
    assert (
        dec(fat["total"]) == Decimal("20.5") and fat["known_entries"] == 1 and fat["incomplete_entries"] == 1
    )
    kcal = summary["nutrients"]["energy_kcal"]
    assert dec(kcal["total"]) == Decimal("850") and kcal["incomplete_entries"] == 0
    only_missing = await log(user, {"kind": "manual", "label": "Tea", "local_date": "2026-10-13"})
    assert only_missing.status_code == 201
    unknown_day = (await user.get("/v1/me/intake/summary?date=2026-10-13")).json()
    assert unknown_day["nutrients"]["energy_kcal"]["total"] is None  # unknown, never 0


async def test_edit_writes_revision_and_delete_is_a_tombstone(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    batch = await cook_batch(user, cat)
    entry = (
        await log(
            user,
            {
                "kind": "cook_portion",
                "cook_event_id": batch["cook_event_id"],
                "portions": "1",
                "local_date": "2026-10-15",
            },
        )
    ).json()
    patched = await user.patch(f"/v1/intake/{entry['id']}", json={"portions": "2", "reason": "seconds"})
    assert patched.status_code == 200, patched.text
    assert value(patched.json(), "energy_kcal") == Decimal("1024.76")
    assert dec((await user.get("/v1/cook-events")).json()[0]["portions_remaining"]) == Decimal("2")
    revisions = await owner_sql(
        "select previous->>'quantity', new->>'quantity', reason from app.intake_revisions where intake_entry_id = :e",
        {"e": entry["id"]},
    )
    assert [tuple(r) for r in revisions] == [("1.000", "2", "seconds")]
    bad = await user.patch(f"/v1/intake/{entry['id']}", json={"kcal": "5"})
    assert bad.status_code == 422
    assert (await user.delete(f"/v1/intake/{entry['id']}")).status_code == 204
    assert (await user.get("/v1/me/intake?date=2026-10-15")).json() == []
    assert (await user.get("/v1/me/intake/summary?date=2026-10-15")).json()["entries"] == 0
    status = await owner_sql("select status from app.intake_entries where id = :e", {"e": entry["id"]})
    assert status[0][0] == "deleted"
    assert (
        await count(
            owner_sql,
            "select count(*) from app.intake_revisions where intake_entry_id = :e",
            {"e": entry["id"]},
        )
        == 2
    )
    # The uneaten portions go back to the batch.
    assert dec((await user.get("/v1/cook-events")).json()[0]["portions_remaining"]) == Decimal("4")


async def test_undo_reports_dependent_intake_but_never_edits_it(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    owner: User = await new_user()
    member: User = await new_user()
    await join_household(owner, member)
    await add(owner, {"ingredient_id": cat.spinach, "quantity": "800"})
    batch = await cook_batch(owner, cat)
    entry = (
        await log(member, {"kind": "cook_portion", "cook_event_id": batch["cook_event_id"], "portions": "1"})
    ).json()
    undone = await owner.post(f"/v1/cook-events/{batch['cook_event_id']}/undo")
    assert undone.status_code == 200 and undone.json()["dependent_intake_entries"] == 1
    mine = (await member.get(f"/v1/me/intake?date={entry['local_date']}")).json()
    assert [e["id"] for e in mine] == [entry["id"]] and mine[0]["nutrition"] == entry["nutrition"]
    blocked = await log(
        member, {"kind": "cook_portion", "cook_event_id": batch["cook_event_id"], "portions": "1"}
    )
    assert blocked.status_code == 409 and blocked.json()["code"] == "cook_undone"


async def test_t14_local_date_uses_profile_time_zone_with_explicit_override(new_user) -> None:
    user: User = await new_user()
    await user.patch("/v1/me/profile", json={"time_zone": "Asia/Kolkata"})
    late = await log(
        user, {"kind": "manual", "label": "Chai", "kcal": "80", "consumed_at": "2026-10-15T20:00:00Z"}
    )
    assert late.json()["local_date"] == "2026-10-16" and late.json()["time_zone"] == "Asia/Kolkata"
    moved = await log(
        user,
        {
            "kind": "manual",
            "label": "Toast",
            "consumed_at": "2026-10-15T20:00:00Z",
            "local_date": "2026-10-15",
        },
    )
    assert moved.json()["local_date"] == "2026-10-15"


async def test_intake_retry_is_idempotent_and_unknown_catalog_food_is_404(new_user) -> None:
    user: User = await new_user()
    key = str(uuid.uuid4())
    body = {"kind": "manual", "label": "Banana", "kcal": "105"}
    first, retry = await log(user, body, key=key), await log(user, body, key=key)
    assert first.status_code == retry.status_code == 201 and first.json() == retry.json()
    assert len((await user.get("/v1/me/intake")).json()) == 1
    catalog = await log(
        user, {"kind": "catalog_food", "food_source_id": str(uuid.uuid4()), "amount": "100", "unit": "g"}
    )
    assert catalog.status_code == 404


async def test_e06_t04_catalog_food_logs_exact_amount_and_keeps_unknowns_null(new_user, owner_sql) -> None:
    food = uuid.uuid4()
    await owner_sql(
        "insert into app.food_sources (id, provider, external_id, data_version, description, rights_class)"
        " values (:id, 'MANUAL', :ext, 'test', 'Test lentils, cooked (fixture)', 'fixture')",
        {"id": food, "ext": food.hex},
    )
    for code, value, unit in (
        ("energy_kcal", "116", "kcal"),
        ("protein_g", "9.02", "g"),
        ("carb_g", "20.13", "g"),
    ):
        await owner_sql(
            "insert into app.food_nutrients (food_source_id, nutrient_code, value, unit) values (:f, :c, :v, :u)",
            {"f": food, "c": code, "v": value, "u": unit},
        )
    user: User = await new_user()
    logged = await log(
        user, {"kind": "catalog_food", "food_source_id": str(food), "amount": "150", "unit": "g"}
    )
    assert logged.status_code == 201, logged.text
    snapshot = (
        await owner_sql(
            "select nutrition_snapshot from app.intake_entries where user_id = :u and entry_kind = 'catalog_food'",
            {"u": str(user.id)},
        )
    )[0][0]
    assert Decimal(snapshot["nutrients"]["energy_kcal"]["value"]) == Decimal("174")
    assert Decimal(snapshot["nutrients"]["protein_g"]["value"]) == Decimal("13.53")
    assert snapshot["nutrients"]["fat_g"] is None and "fat_g" in snapshot["missing"]
    no_conversion = await log(
        user, {"kind": "catalog_food", "food_source_id": str(food), "amount": "1", "unit": "cup"}
    )
    assert no_conversion.status_code == 422 and no_conversion.json()["code"] == "no_conversion"
