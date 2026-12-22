"""Weekly plans and soft reservations (C2-C, Cycle 2 gate: plans are proposed use and
reservations cannot make stock negative)."""

import asyncio
import uuid
from decimal import Decimal

import pytest

from cookcircle_api.worker import drain
from tests.conftest import User
from tests.cycle2 import WEEK, availability, movements, plan_item, switch
from tests.kitchen import add, dec, join_household, lot_of, make_catalog


async def test_plan_reserves_known_stock_and_never_changes_physical_stock(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    hid = (await user.get("/v1/household")).json()["id"]
    spinach = (await add(user, {"ingredient_id": cat.spinach, "quantity": "300"}))["items"][0]["lot"]
    await add(user, {"ingredient_id": cat.chickpeas})  # amount unknown
    before = (await user.get("/v1/pantry")).json()
    moved = await movements(owner_sql, hid)

    response = await plan_item(user, cat.recipe_id)
    assert response.status_code == 201, response.text
    lines = {line["ingredient_id"]: line for line in response.json()["reservations"]}
    assert lines[cat.spinach]["outcome"] == "reserved" and dec(lines[cat.spinach]["reserved"]) == Decimal(200)
    # Unknown amounts are never reserved or guessed (D-016); missing stock is simply not held.
    assert lines[cat.chickpeas]["outcome"] == "check_pantry" and dec(lines[cat.chickpeas]["reserved"]) == 0
    assert lines[cat.salt]["outcome"] == "not_in_pantry"

    after = (await user.get("/v1/pantry")).json()
    assert after == before  # same quantities, versions and pantry revision
    assert dec((await lot_of(user, spinach["id"]))["quantity"]) == Decimal(300)
    assert await movements(owner_sql, hid) == moved  # a plan is not a stock movement
    held = (await availability(user))[spinach["id"]]
    assert dec(held["quantity"]) == 300 and dec(held["reserved"]) == 200 and dec(held["available"]) == 100

    plan = (await user.get(f"/v1/meal-plans/{WEEK}")).json()
    assert [i["status"] for i in plan["items"]] == ["planned"]
    assert plan["items"][0]["reservations"][0]["lots"][0]["lot_id"] == spinach["id"]


async def test_over_reservation_is_409_and_available_never_goes_negative(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "300"}))["items"][0]["lot"]
    assert (await plan_item(user, cat.recipe_id)).status_code == 201

    second = await plan_item(user, cat.recipe_id, day="2026-10-20")
    assert second.status_code == 409 and second.json()["code"] == "over_reservation"
    short = next(x for x in second.json()["lines"] if x["ingredient_id"] == cat.spinach)
    assert short["outcome"] == "short" and dec(short["reserved"]) == 100 and dec(short["needed"]) == 200
    assert dec((await availability(user))[lot["id"]]["available"]) == 100  # the 409 wrote nothing

    partial = await plan_item(user, cat.recipe_id, day="2026-10-20", accept_partial=True)
    assert partial.status_code == 201
    held = (await availability(user))[lot["id"]]
    assert dec(held["reserved"]) == 300 and dec(held["available"]) == 0

    third = await plan_item(user, cat.recipe_id, day="2026-10-21", accept_partial=True)
    assert third.status_code == 201
    line = next(x for x in third.json()["reservations"] if x["ingredient_id"] == cat.spinach)
    assert line["outcome"] == "short" and dec(line["reserved"]) == 0
    held = (await availability(user))[lot["id"]]
    assert dec(held["reserved"]) == 300 and dec(held["available"]) == 0


async def test_concurrent_plans_cannot_both_hold_the_last_stock(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "200"}))["items"][0]["lot"]
    results = await asyncio.gather(
        plan_item(user, cat.recipe_id, day="2026-10-20"), plan_item(user, cat.recipe_id, day="2026-10-21")
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    held = (await availability(user))[lot["id"]]
    assert dec(held["reserved"]) == 200 and dec(held["available"]) == 0


async def test_database_guard_rejects_a_reservation_beyond_known_stock(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    hid = (await user.get("/v1/household")).json()["id"]
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "300"}))["items"][0]["lot"]
    item = (await plan_item(user, cat.recipe_id)).json()
    with pytest.raises(Exception, match="exceeds available stock"):
        await owner_sql(
            "insert into app.inventory_reservations (household_id, meal_plan_item_id, pantry_lot_id,"
            " ingredient_id, quantity, unit) values (:h, :i, :l, :g, 101, 'g')",
            {"h": hid, "i": item["id"], "l": lot["id"], "g": cat.spinach},
        )


async def test_cooking_a_planned_meal_marks_it_cooked_and_releases_holds(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    other = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "500"}))["items"][0]["lot"]
    item = (await plan_item(user, cat.recipe_id)).json()

    wrong = await user.post(
        "/v1/cook-events",
        json={"recipe_id": other.recipe_id, "servings": "2", "meal_plan_item_id": item["id"]},
    )
    assert wrong.status_code == 422 and wrong.json()["code"] == "meal_plan_item_mismatch"

    cooked = await user.post(
        "/v1/cook-events",
        json={"recipe_id": cat.recipe_id, "servings": "2", "meal_plan_item_id": item["id"]},
    )
    assert cooked.status_code == 201, cooked.text
    # Physical stock is deducted by the cook exactly once; reservations are released, not deducted.
    assert dec((await lot_of(user, lot["id"]))["quantity"]) == Decimal(300)
    await drain()
    plan = (await user.get(f"/v1/meal-plans/{WEEK}")).json()
    assert plan["items"][0]["status"] == "cooked"
    assert plan["items"][0]["cook_event_id"] == cooked.json()["cook_event_id"]
    assert plan["items"][0]["reservations"] == []
    held = (await availability(user))[lot["id"]]
    assert dec(held["reserved"]) == 0 and dec(held["available"]) == 300
    rows = await owner_sql(
        "select status, release_reason from app.inventory_reservations where meal_plan_item_id = :i",
        {"i": item["id"]},
    )
    assert rows and all(r[0] == "released" and r[1] == "cooked" for r in rows)

    again = await user.post(
        "/v1/cook-events",
        json={"recipe_id": cat.recipe_id, "servings": "2", "meal_plan_item_id": item["id"]},
    )
    assert again.status_code == 409 and again.json()["code"] == "meal_plan_item_closed"


async def test_stock_used_after_planning_clamps_availability_at_zero(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "200"}))["items"][0]["lot"]
    assert (await plan_item(user, cat.recipe_id)).status_code == 201
    # Someone cooks without linking the plan: physical reality wins, availability never goes negative.
    cooked = await user.post("/v1/cook-events", json={"recipe_id": cat.recipe_id, "servings": "1"})
    assert cooked.status_code == 201
    held = (await availability(user))[lot["id"]]
    assert dec(held["quantity"]) == 100 and dec(held["reserved"]) == 200
    assert dec(held["available"]) == 0 and held["over_reserved"] is True


async def test_skip_releases_holds_and_replanning_reserves_again(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "300"}))["items"][0]["lot"]
    item = (await plan_item(user, cat.recipe_id)).json()

    stale = await user.patch(
        f"/v1/meal-plan-items/{item['id']}", json={"expected_version": 9, "status": "skipped"}
    )
    assert stale.status_code == 409 and stale.json()["code"] == "stale_version"
    skipped = await user.patch(
        f"/v1/meal-plan-items/{item['id']}", json={"expected_version": 1, "status": "skipped"}
    )
    assert skipped.status_code == 200 and skipped.json()["status"] == "skipped"
    assert dec((await availability(user))[lot["id"]]["reserved"]) == 0

    back = await user.patch(
        f"/v1/meal-plan-items/{item['id']}",
        json={"expected_version": 2, "status": "planned", "servings": "3"},
    )
    assert back.status_code == 200, back.text
    assert dec((await availability(user))[lot["id"]]["reserved"]) == 300

    assert (await user.delete(f"/v1/meal-plan-items/{item['id']}")).status_code == 204
    assert dec((await availability(user))[lot["id"]]["reserved"]) == 0


async def test_plans_are_household_scoped(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    owner: User = await new_user()
    member: User = await new_user()
    stranger: User = await new_user()
    await join_household(owner, member)
    item = (await plan_item(owner, cat.recipe_id)).json()
    assert (await member.get(f"/v1/meal-plans/{WEEK}")).json()["items"][0]["id"] == item["id"]
    assert (await stranger.get(f"/v1/meal-plans/{WEEK}")).status_code == 404
    patch = await stranger.patch(
        f"/v1/meal-plan-items/{item['id']}", json={"expected_version": 1, "status": "skipped"}
    )
    assert patch.status_code == 404
    assert (await stranger.delete(f"/v1/meal-plan-items/{item['id']}")).status_code == 404


async def test_week_bounds_and_plan_creation(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    created = await user.put(f"/v1/meal-plans/{WEEK}")
    assert created.status_code == 201 and created.json()["week_end"] == "2026-10-25"
    assert (await user.put(f"/v1/meal-plans/{WEEK}")).status_code == 200
    outside = await plan_item(user, cat.recipe_id, day="2026-10-26")
    assert outside.status_code == 422 and outside.json()["code"] == "outside_week"


async def test_planning_switch_off_hides_planning(new_user, owner_sql) -> None:
    user: User = await new_user()
    async with switch(owner_sql, "planning.enabled", False):
        for response in (
            await user.get(f"/v1/meal-plans/{WEEK}"),
            await user.get("/v1/shopping-lists"),
            await user.get("/v1/leftovers"),
            await user.get("/v1/pantry/availability"),
        ):
            assert response.status_code == 404 and response.json()["code"] == "planning_unavailable"


async def test_private_draft_recipes_cannot_go_in_the_shared_plan(new_user, owner_sql) -> None:
    user: User = await new_user()
    tag = uuid.uuid4().hex[:8]
    recipe = (
        await owner_sql(
            "insert into app.recipes (slug, owner_type, author_id, status, trust_tier)"
            " values (:s, 'user', :u, 'draft', 0) returning id",
            {"s": f"my-draft-{tag}", "u": str(user.id)},
        )
    )[0][0]
    version = (
        await owner_sql(
            "insert into app.recipe_versions (recipe_id, version_number, title, cuisine, steps, yield_servings,"
            " time_minutes, review_state) values (:r, 1, 'Draft', 'indian', array['Cook'], 2, 10, 'draft')"
            " returning id",
            {"r": recipe},
        )
    )[0][0]
    await owner_sql(
        "update app.recipes set current_version_id = :v where id = :r", {"v": version, "r": recipe}
    )
    response = await plan_item(user, str(recipe))
    assert response.status_code == 422 and response.json()["code"] == "recipe_not_shared"


async def test_undoing_a_planned_cook_reopens_the_meal_and_reserves_again(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    lot = (await add(user, {"ingredient_id": cat.spinach, "quantity": "500"}))["items"][0]["lot"]
    item = (await plan_item(user, cat.recipe_id)).json()
    cooked = await user.post(
        "/v1/cook-events",
        json={"recipe_id": cat.recipe_id, "servings": "2", "meal_plan_item_id": item["id"]},
    )
    await drain()
    undo = await user.post(f"/v1/cook-events/{cooked.json()['cook_event_id']}/undo")
    assert undo.status_code == 200, undo.text
    await drain()
    plan = (await user.get(f"/v1/meal-plans/{WEEK}")).json()
    reopened = plan["items"][0]
    assert reopened["status"] == "planned" and reopened["cook_event_id"] is None
    assert dec((await lot_of(user, lot["id"]))["quantity"]) == Decimal(500)  # undo restored the stock
    assert dec((await availability(user))[lot["id"]]["reserved"]) == 200  # and the meal holds it again
