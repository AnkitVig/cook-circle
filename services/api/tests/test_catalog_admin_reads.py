"""Admin console reads: draft listing, version content, content rights, unmapped food search."""

import uuid

from tests.conftest import User
from tests.rec_fixtures import rid, seed_rec_catalog


async def staff(new_user, owner_sql, role: str) -> User:
    user: User = await new_user(aal="aal2")
    await owner_sql(
        "insert into app.staff_roles (user_id, role) values (:u, :r)", {"u": str(user.id), "r": role}
    )
    return user


async def test_editor_lists_drafts_and_reads_version_content(new_user, owner_sql) -> None:
    await seed_rec_catalog(owner_sql)
    draft = uuid.uuid4()
    await owner_sql(
        "insert into app.recipes (id, slug, owner_type, status) values (:id, :slug, 'catalog', 'draft')",
        {"id": draft, "slug": f"draft-{draft.hex[:6]}"},
    )
    version = uuid.uuid4()
    await owner_sql(
        "insert into app.recipe_versions (id, recipe_id, version_number, title, cuisine, steps, yield_servings,"
        " time_minutes) values (:v, :r, 1, 'Draft dal', 'indian', array['Boil'], 2, 30)",
        {"v": version, "r": draft},
    )
    editor = await staff(new_user, owner_sql, "editor")
    drafts = (await editor.get("/v1/admin/recipes?status=draft")).json()
    assert any(r["id"] == str(draft) and r["title"] == "Draft dal" for r in drafts)
    current = (
        await owner_sql(
            "select current_version_id from app.recipes where id = :r", {"r": rid("rx_dal_tadka")}
        )
    )[0][0]
    detail = (await editor.get(f"/v1/admin/recipe-versions/{current}")).json()
    assert detail["title"] == "Dal Tadka" and detail["ingredients"][0]["food_state"] == "raw"

    plain: User = await new_user()
    assert (await plain.get("/v1/admin/recipes")).status_code == 403
    aal1: User = await new_user()
    await owner_sql("insert into app.staff_roles (user_id, role) values (:u, 'editor')", {"u": str(aal1.id)})
    assert (await aal1.get("/v1/admin/recipes")).json()["code"] == "mfa_required"


async def test_content_rights_create_and_list_is_audited(new_user, owner_sql) -> None:
    editor = await staff(new_user, owner_sql, "editor")
    created = await editor.post(
        "/v1/admin/content-rights",
        json={
            "owner": "Test kitchen",
            "license_type": "commissioned",
            "display_allowed": True,
            "source_url": "https://example.com/x",
        },
    )
    assert created.status_code == 201 and created.json()["training_allowed"] is False
    listed = (await editor.get("/v1/admin/content-rights")).json()
    assert created.json()["id"] in [r["id"] for r in listed]
    audit = await owner_sql(
        "select count(*) from app.audit_events where action = 'rights.create' and resource_id = :r",
        {"r": created.json()["id"]},
    )
    assert audit[0][0] == 1
    key = {"Idempotency-Key": "rights-double-submit"}
    body = {"owner": "Dup kitchen", "license_type": "owned"}
    first = await editor.post("/v1/admin/content-rights", json=body, headers=key)
    second = await editor.post("/v1/admin/content-rights", json=body, headers=key)
    assert first.json()["id"] == second.json()["id"]
    bad = await editor.post(
        "/v1/admin/content-rights",
        json={"owner": "x", "license_type": "y", "source_url": "javascript:alert(1)"},
    )
    assert bad.status_code == 422


async def test_reviewer_searches_unmapped_foods(new_user, owner_sql) -> None:
    food = uuid.uuid4()
    await owner_sql(
        "insert into app.food_sources (id, provider, external_id, data_version, description, rights_class)"
        " values (:id, 'MANUAL', :e, 'test', 'Paneer, fresh (unmapped fixture)', 'fixture')",
        {"id": food, "e": food.hex},
    )
    reviewer = await staff(new_user, owner_sql, "nutrition_reviewer")
    hits = (await reviewer.get("/v1/admin/foods?q=paneer")).json()
    hit = next(h for h in hits if h["id"] == str(food))
    assert hit["reviewed_mappings"] == 0 and hit["kcal_per_100g"] is None
    editor_only = await staff(new_user, owner_sql, "editor")
    assert (await editor_only.get("/v1/admin/foods?q=paneer")).status_code == 403
