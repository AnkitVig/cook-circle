"""Shopping lists (C2-C, D-081) and leftovers (C2-D).

Purchase is not stock (constitution I): ticking never adds stock; only the explicit
add-to-pantry action does. Leftovers are cooked portions and never touch raw pantry stock.
"""

from decimal import Decimal

from tests.conftest import User
from tests.cycle2 import WEEK, movements, plan_item
from tests.kitchen import add, dec, join_household, make_catalog


async def _list(user: User) -> dict:
    response = await user.post(f"/v1/meal-plans/{WEEK}/shopping-list")
    assert response.status_code == 201, response.text
    return response.json()


async def test_list_subtracts_available_stock_and_flags_unknown_amounts(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    await add(user, {"ingredient_id": cat.spinach, "quantity": "150"})
    await add(user, {"ingredient_id": cat.chickpeas})  # amount unknown
    assert (await plan_item(user, cat.recipe_id, accept_partial=True)).status_code == 201
    assert (
        await plan_item(user, cat.recipe_id, day="2026-10-21", servings="1", accept_partial=True)
    ).status_code == 201

    items = {i["ingredient_id"]: i for i in (await _list(user))["items"]}
    # Needs 200 + 100 spinach; 150 is held by the plan, so 150 is left to buy.
    assert items[cat.spinach]["kind"] == "to_buy"
    assert dec(items[cat.spinach]["quantity"]) == Decimal(150) and items[cat.spinach]["unit"] == "g"
    # The household has chickpeas of unknown amount: "check pantry", never a guessed amount.
    assert items[cat.chickpeas]["kind"] == "check_pantry" and items[cat.chickpeas]["quantity"] is None
    # Salt is a staple but not in the pantry: it is listed, never assumed (FR-03).
    assert items[cat.salt]["kind"] == "to_buy" and dec(items[cat.salt]["quantity"]) == Decimal("7.5")


async def test_enough_free_stock_means_nothing_to_buy(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    await add(
        user,
        {"ingredient_id": cat.spinach, "quantity": "1000"},
        {"ingredient_id": cat.chickpeas, "quantity": "1000"},
        {"ingredient_id": cat.salt, "quantity": "100"},
    )
    assert (await plan_item(user, cat.recipe_id)).status_code == 201
    assert (await _list(user))["items"] == []


async def test_ticking_never_adds_stock_but_add_to_pantry_does(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    hid = (await user.get("/v1/household")).json()["id"]
    assert (await plan_item(user, cat.recipe_id)).status_code == 201
    lst = await _list(user)
    salt = next(i for i in lst["items"] if i["ingredient_id"] == cat.salt)
    before = (await user.get("/v1/pantry")).json()
    moved = await movements(owner_sql, hid)

    ticked = await user.patch(f"/v1/shopping-lists/{lst['id']}/items/{salt['id']}", json={"checked": True})
    assert ticked.status_code == 200 and ticked.json()["checked"] is True
    assert ticked.json()["added_to_pantry_at"] is None
    assert (await user.get("/v1/pantry")).json() == before
    assert await movements(owner_sql, hid) == moved

    added = await user.post(
        f"/v1/shopping-lists/{lst['id']}/add-to-pantry",
        json={"items": [{"item_id": salt["id"], "quantity": "500", "location": "pantry"}]},
    )
    assert added.status_code == 200, added.text
    body = added.json()
    assert body["pantry_revision"] == before["pantry_revision"] + 1
    lot_id = body["items"][0]["pantry_lot_id"]
    lots = (await user.get("/v1/pantry")).json()["lots"]
    lot = next(x for x in lots if x["id"] == lot_id)
    assert lot["ingredient"]["id"] == cat.salt and dec(lot["quantity"]) == Decimal(500)

    again = await user.post(
        f"/v1/shopping-lists/{lst['id']}/add-to-pantry", json={"items": [{"item_id": salt["id"]}]}
    )
    assert again.status_code == 409 and again.json()["code"] == "already_added"


async def test_manual_items_regeneration_and_exports(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    await add(user, {"ingredient_id": cat.chickpeas})
    assert (await plan_item(user, cat.recipe_id)).status_code == 201
    lst = await _list(user)
    manual = await user.post(
        f"/v1/shopping-lists/{lst['id']}/items", json={"label": "Dish soap", "quantity": "1", "unit": "pcs"}
    )
    assert manual.status_code == 201 and manual.json()["source"] == "manual"
    spinach = next(i for i in lst["items"] if i["ingredient_id"] == cat.spinach)
    await user.patch(f"/v1/shopping-lists/{lst['id']}/items/{spinach['id']}", json={"checked": True})

    regenerated = await _list(user)
    assert regenerated["id"] == lst["id"]
    labels = [i["label"] for i in regenerated["items"]]
    assert "Dish soap" in labels and labels.count("Spinach") == 1  # ticked line kept, not duplicated

    text = await user.get(f"/v1/shopping-lists/{lst['id']}/export.txt")
    assert text.status_code == 200 and text.headers["content-type"].startswith("text/plain")
    assert "[x] Spinach (200 g)" in text.text
    assert "[ ] Chickpeas (check pantry)" in text.text
    assert "[ ] Dish soap (1 pcs)" in text.text
    assert text.text.startswith(f"Week of {WEEK}")

    pdf = await user.get(f"/v1/shopping-lists/{lst['id']}/export.pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-1.7") and pdf.content.rstrip().endswith(b"%%EOF")
    assert b"(Week of 2026-10-19)" in pdf.content and b"/Lang (en-CA)" in pdf.content
    assert b"([ ] Dish soap \\(1 pcs\\))" in pdf.content  # real, extractable text

    summaries = (await user.get("/v1/shopping-lists")).json()
    assert summaries[0]["id"] == lst["id"] and summaries[0]["checked_count"] == 1


async def test_shopping_lists_are_household_scoped(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    owner: User = await new_user()
    member: User = await new_user()
    stranger: User = await new_user()
    await join_household(owner, member)
    assert (await plan_item(owner, cat.recipe_id)).status_code == 201
    lst = await _list(owner)
    assert (await member.get(f"/v1/shopping-lists/{lst['id']}")).status_code == 200
    assert (await stranger.get(f"/v1/shopping-lists/{lst['id']}")).status_code == 404
    assert (await stranger.get(f"/v1/shopping-lists/{lst['id']}/export.txt")).status_code == 404
    item = lst["items"][0]
    tick = await stranger.patch(f"/v1/shopping-lists/{lst['id']}/items/{item['id']}", json={"checked": True})
    assert tick.status_code == 404


async def _cook(user: User, recipe_id: str, servings: str = "4") -> dict:
    response = await user.post(
        "/v1/cook-events", json={"recipe_id": recipe_id, "servings": servings, "accept_shortfall": True}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_leftovers_never_touch_the_pantry(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    user: User = await new_user()
    hid = (await user.get("/v1/household")).json()["id"]
    await add(user, {"ingredient_id": cat.spinach, "quantity": "800"})
    cook = await _cook(user, cat.recipe_id)
    before = (await user.get("/v1/pantry")).json()
    moved = await movements(owner_sql, hid)

    created = await user.post(
        "/v1/leftovers",
        json={"cook_event_id": cook["cook_event_id"], "portions": "3", "location": "fridge"},
    )
    assert created.status_code == 201, created.text
    batch = created.json()
    assert dec(batch["portions"]) == 3 and batch["status"] == "active" and batch["title"] == "Chana saag"
    assert batch["use_by_hint"] is None  # never invented (FR-03)

    too_many = await user.post(
        "/v1/leftovers", json={"cook_event_id": cook["cook_event_id"], "portions": "2"}
    )
    assert too_many.status_code == 409 and too_many.json()["code"] == "portions_exceed_batch"
    assert too_many.json()["available_portions"] == "1.00"
    rest = await user.post(
        "/v1/leftovers", json={"cook_event_id": cook["cook_event_id"], "location": "freezer"}
    )
    assert rest.status_code == 201 and dec(rest.json()["portions"]) == 1

    eaten = await user.patch(f"/v1/leftovers/{batch['id']}", json={"expected_version": 1, "portions": "1"})
    assert eaten.status_code == 200 and dec(eaten.json()["portions"]) == 1
    finished = await user.patch(f"/v1/leftovers/{batch['id']}", json={"expected_version": 2, "portions": "0"})
    assert finished.json()["status"] == "finished"
    discarded = await user.post(f"/v1/leftovers/{rest.json()['id']}/discard")
    assert discarded.status_code == 200 and discarded.json()["status"] == "discarded"

    assert (await user.get("/v1/pantry")).json() == before
    assert await movements(owner_sql, hid) == moved
    assert (await user.get("/v1/leftovers")).json() == []
    assert len((await user.get("/v1/leftovers", params={"include_closed": "true"})).json()) == 2


async def test_leftovers_are_household_scoped_and_need_a_live_cook(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    owner: User = await new_user()
    member: User = await new_user()
    stranger: User = await new_user()
    await join_household(owner, member)
    cook = await _cook(owner, cat.recipe_id, servings="2")
    batch = (await owner.post("/v1/leftovers", json={"cook_event_id": cook["cook_event_id"]})).json()
    assert [b["id"] for b in (await member.get("/v1/leftovers")).json()] == [batch["id"]]
    assert (await stranger.get("/v1/leftovers")).json() == []
    assert (await stranger.post(f"/v1/leftovers/{batch['id']}/discard")).status_code == 404
    foreign = await stranger.post("/v1/leftovers", json={"cook_event_id": cook["cook_event_id"]})
    assert foreign.status_code == 404

    other = await _cook(owner, cat.recipe_id, servings="2")
    assert (await owner.post(f"/v1/cook-events/{other['cook_event_id']}/undo")).status_code == 200
    undone = await owner.post("/v1/leftovers", json={"cook_event_id": other["cook_event_id"]})
    assert undone.status_code == 409 and undone.json()["code"] == "cook_undone"
