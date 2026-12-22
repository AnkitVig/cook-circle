"""Catalog privacy-review fixes: inactive accounts, draft versions, rights rows, editor scope."""

import uuid

from sqlalchemy import text

from cookcircle_api.db import scoped_session
from tests.conftest import User
from tests.rec_fixtures import rid, seed_rec_catalog


async def test_suspended_account_cannot_use_catalog_with_its_token(new_user, owner_sql) -> None:
    await seed_rec_catalog(owner_sql)
    user: User = await new_user()
    assert (await user.get("/v1/recipes")).status_code == 200
    await owner_sql("update app.profiles set status = 'suspended' where id = :u", {"u": str(user.id)})
    response = await user.get("/v1/recipes")
    assert response.status_code == 403 and response.json()["code"] == "account_inactive"


async def test_unpublished_draft_version_is_hidden_from_anonymous_readers(new_user, owner_sql) -> None:
    await seed_rec_catalog(owner_sql)
    draft = uuid.uuid4()
    await owner_sql(
        "insert into app.recipe_versions (id, recipe_id, version_number, title, cuisine, steps, yield_servings,"
        " time_minutes, review_state) values (:v, :r, 99, 'Secret draft', 'indian', array['x'], 2, 10, 'draft')",
        {"v": draft, "r": rid("rx_dal_tadka")},
    )
    async with scoped_session(None) as session:
        hidden = await session.execute(
            text("select count(*) from app.recipe_versions where id = :v"), {"v": draft}
        )
        assert hidden.scalar_one() == 0
        current = await session.execute(
            text("select count(*) from app.recipe_versions where recipe_id = :r"), {"r": rid("rx_dal_tadka")}
        )
        assert current.scalar_one() >= 1
    editor: User = await new_user(aal="aal2")
    await owner_sql(
        "insert into app.staff_roles (user_id, role) values (:u, 'editor')", {"u": str(editor.id)}
    )
    async with scoped_session(editor.id, None, "aal2") as session:
        seen = await session.execute(
            text("select count(*) from app.recipe_versions where id = :v"), {"v": draft}
        )
        assert seen.scalar_one() == 1


async def test_rights_rows_are_public_only_when_display_is_allowed(owner_sql) -> None:
    await seed_rec_catalog(owner_sql)
    rights = uuid.uuid4()
    await owner_sql(
        "insert into app.content_rights (id, owner, license_type, display_allowed, training_allowed)"
        " values (:id, 'Test', 'owned', false, false)",
        {"id": rights},
    )
    await owner_sql(
        "update app.recipe_versions set rights_id = :r where id = (select current_version_id from app.recipes"
        " where id = :rec)",
        {"r": rights, "rec": rid("rx_jeera_rice")},
    )
    q = text("select count(*) from app.content_rights where id = :r")
    async with scoped_session(None) as session:
        assert (await session.execute(q, {"r": rights})).scalar_one() == 0
    await owner_sql("update app.content_rights set display_allowed = true where id = :r", {"r": rights})
    async with scoped_session(None) as session:
        assert (await session.execute(q, {"r": rights})).scalar_one() == 1


async def test_catalog_editor_cannot_act_on_user_recipe_versions(new_user, owner_sql) -> None:
    author: User = await new_user()
    recipe_id, version_id = uuid.uuid4(), uuid.uuid4()
    await owner_sql(
        "insert into app.recipes (id, slug, owner_type, author_id, status, trust_tier)"
        " values (:id, :slug, 'user', :a, 'draft', 0)",
        {"id": recipe_id, "slug": f"user-{recipe_id.hex[:8]}", "a": str(author.id)},
    )
    await owner_sql(
        "insert into app.recipe_versions (id, recipe_id, version_number, title, cuisine, steps, yield_servings,"
        " time_minutes) values (:v, :r, 1, 'My recipe', 'indian', array['x'], 2, 10)",
        {"v": version_id, "r": recipe_id},
    )
    editor: User = await new_user(aal="aal2")
    await owner_sql(
        "insert into app.staff_roles (user_id, role) values (:u, 'editor')", {"u": str(editor.id)}
    )
    response = await editor.get(f"/v1/admin/recipe-versions/{version_id}/publish-check")
    assert response.status_code == 404
