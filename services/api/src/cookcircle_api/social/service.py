"""Post assembly and visibility helpers shared by posts, profiles and feeds.

Every read runs in the caller's RLS-scoped session, so the database decides which posts, recipes,
media and tags the viewer may see; these helpers add the domain filters RLS cannot express
(mutes, tags of people who left the household, tombstones).
"""

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.errors import ApiError
from cookcircle_api.nutrition.rounding import CORE_CODES
from cookcircle_api.social import schemas as s

MACRO_LABEL = "Recipe estimate per serving"


def macro_snapshot_from(snapshot: dict[str, Any] | None) -> dict[str, Any] | None:
    """The recipe version's per-serving estimate, only when complete (FR-07: no partial macros)."""
    if not snapshot or snapshot.get("status") != "complete" or snapshot.get("basis") != "per_serving":
        return None
    nutrients = snapshot.get("nutrients") or {}
    out: dict[str, Any] = {"label": MACRO_LABEL}
    for code in CORE_CODES:
        entry = nutrients.get(code)
        out[code] = entry.get("display") if isinstance(entry, dict) else None
    return out


def author_out(row: Any) -> s.AuthorOut:
    return s.AuthorOut(
        handle=row.handle,
        display_name=row.display_name,
        avatar_media_id=row.avatar_media_id,
        verified_kind=row.verified_kind,
    )


POSTS_SQL = """
select a.id, a.author_id, a.caption, a.visibility, a.show_macros, a.macro_snapshot, a.status,
       a.created_at, a.edited_at, a.recipe_version_id, a.is_food_update, a.kind, a.circle_id, a.expires_at,
       p.handle::text as handle, p.display_name, p.avatar_media_id, p.verified_kind,
       coalesce(c.reactions, 0) as reactions, coalesce(c.comments, 0) as comments,
       app.is_content_held('post', a.id) as held,
       (select r.kind from app.activity_reactions r where r.activity_id = a.id and r.user_id = :me) as my_reaction
from app.public_activities a
join app.public_profiles p on p.user_id = a.author_id
left join app.activity_counters c on c.activity_id = a.id
where a.id = any(:ids) and a.status <> 'deleted'
"""


async def load_posts(session: AsyncSession, viewer: uuid.UUID, ids: list[uuid.UUID]) -> list[s.PostOut]:
    """Posts in the order given; anything the viewer may not see is dropped."""
    if not ids:
        return []
    rows = {r.id: r for r in (await session.execute(text(POSTS_SQL), {"ids": ids, "me": viewer})).all()}
    if not rows:
        return []
    visible_ids = list(rows)
    version_ids = [r.recipe_version_id for r in rows.values() if r.recipe_version_id]
    recipes: dict[uuid.UUID, s.RecipeRef] = {}
    if version_ids:
        for v in (
            await session.execute(
                text(
                    "select v.id as version_id, v.title, v.emoji, r.id as recipe_id, r.owner_type"
                    " from app.recipe_versions v join app.recipes r on r.id = v.recipe_id"
                    " where v.id = any(:v) and r.status <> 'withdrawn'"
                ),
                {"v": version_ids},
            )
        ).all():
            recipes[v.version_id] = s.RecipeRef(
                recipe_id=v.recipe_id, title=v.title, emoji=v.emoji, community=v.owner_type == "user"
            )
    media: dict[uuid.UUID, list[s.MediaRef]] = defaultdict(list)
    for m in (
        await session.execute(
            text(
                "select pm.activity_id, m.id, m.variants from app.public_activity_media pm"
                " join app.media_assets m on m.id = pm.media_asset_id"
                " where pm.activity_id = any(:ids) and m.scan_state = 'published' and m.visibility = 'public'"
                " order by pm.activity_id, pm.position"
            ),
            {"ids": visible_ids},
        )
    ).all():
        media[m.activity_id].append(s.MediaRef(id=m.id, variants=dict(m.variants or {})))
    circle_ids = list({r.circle_id for r in rows.values() if r.circle_id})
    circles: dict[uuid.UUID, s.CircleRef] = {}
    if circle_ids:
        for c in (
            await session.execute(
                text("select id, name from app.circles where id = any(:c)"), {"c": circle_ids}
            )
        ).all():
            circles[c.id] = s.CircleRef(id=c.id, name=c.name)
    dishes: dict[uuid.UUID, list[s.DishOut]] = defaultdict(list)
    for d in (
        await session.execute(
            text(
                "select d.activity_id, d.label, r.id as recipe_id, v.title, v.emoji, r.owner_type"
                " from app.activity_dishes d"
                " left join app.recipes r on r.id = d.recipe_id and r.status <> 'withdrawn'"
                "   and app.can_view_recipe(r.id)"
                " left join app.recipe_versions v on v.id = r.current_version_id"
                " where d.activity_id = any(:ids) order by d.activity_id, d.position"
            ),
            {"ids": visible_ids},
        )
    ).all():
        ref = (
            s.RecipeRef(recipe_id=d.recipe_id, title=d.title, emoji=d.emoji, community=d.owner_type == "user")
            if d.recipe_id and d.title
            else None
        )
        dishes[d.activity_id].append(s.DishOut(label=d.label, recipe=ref))
    tags: dict[uuid.UUID, list[s.AuthorOut]] = defaultdict(list)
    for t in (
        await session.execute(
            text(
                "select t.activity_id, p.handle::text as handle, p.display_name, p.avatar_media_id,"
                " p.verified_kind from app.activity_tags t"
                " join app.public_activities a on a.id = t.activity_id"
                " join app.public_profiles p on p.user_id = t.tagged_user_id"
                " where t.activity_id = any(:ids) and t.status = 'accepted'"
                "   and app.is_active_member(t.tagged_user_id, a.household_id)"
                "   and not app.is_blocked_between(t.tagged_user_id, :me)"
                " order by t.created_at"
            ),
            {"ids": visible_ids, "me": viewer},
        )
    ).all():
        tags[t.activity_id].append(author_out(t))
    out = []
    for pid in ids:
        r = rows.get(pid)
        if r is None:
            continue
        mine = r.author_id == viewer
        state: Any = None
        if mine and r.status == "hidden_by_moderation":
            state = "hidden_by_moderation"
        elif mine and r.held:
            state = "held_for_review"
        macros = None
        if r.show_macros and r.macro_snapshot:
            macros = s.MacrosOut.model_validate(r.macro_snapshot)
        out.append(
            s.PostOut(
                id=r.id,
                author=author_out(r),
                caption=r.caption,
                visibility=r.visibility,
                is_food_update=r.is_food_update,
                kind=r.kind,
                circle=circles.get(r.circle_id) if r.circle_id else None,
                dishes=dishes.get(r.id, []),
                expires_at=r.expires_at,
                recipe=recipes.get(r.recipe_version_id) if r.recipe_version_id else None,
                media=media.get(r.id, []),
                tags=tags.get(r.id, []),
                counts=s.Counts(reactions=r.reactions, comments=r.comments),
                my_reaction=r.my_reaction,
                is_mine=mine,
                moderation_state=state,
                created_at=r.created_at,
                edited_at=r.edited_at,
                macros=macros,
            )
        )
    return out


async def interactable_post(session: AsyncSession, viewer: uuid.UUID, post_id: uuid.UUID) -> Any:
    """A post the viewer can react to or comment on: visible, active, not held, not blocked."""
    row = (
        await session.execute(
            text(
                "select a.id, a.author_id, a.status, app.is_content_held('post', a.id) as held"
                " from app.public_activities a where a.id = :p"
            ),
            {"p": post_id},
        )
    ).first()
    if row is None or row.status != "active" or row.held:
        raise ApiError(404, "not_found", "Post not found")
    blocked = (
        await session.execute(
            text("select app.is_blocked_between(:a, :b)"), {"a": row.author_id, "b": viewer}
        )
    ).scalar_one()
    if blocked:
        raise ApiError(404, "not_found", "Post not found")
    return row


def comment_tree(rows: list[Any], viewer: uuid.UUID, hidden_authors: set[uuid.UUID]) -> list[s.CommentOut]:
    """One level of replies. Tombstones stay only when they still hold visible replies (gap 15)."""
    by_parent: dict[uuid.UUID | None, list[Any]] = defaultdict(list)
    for r in rows:
        by_parent[r.parent_id].append(r)

    def build(r: Any) -> s.CommentOut | None:
        if r.author_id is not None and r.author_id in hidden_authors:
            return None
        deleted = r.status == "deleted"
        author = (
            s.AuthorOut(
                handle=r.handle,
                display_name=r.display_name,
                avatar_media_id=r.avatar_media_id,
                verified_kind=r.verified_kind,
            )
            if (not deleted and r.handle is not None)
            else None
        )
        return s.CommentOut(
            id=r.id,
            author=author,
            body=None if deleted else r.body,
            deleted=deleted,
            display="Deleted comment" if deleted else None,
            is_mine=r.author_id == viewer,
            moderation_state="hidden_by_moderation" if r.status == "hidden_by_moderation" else None,
            created_at=r.created_at,
        )

    out = []
    for top in by_parent[None]:
        node = build(top)
        if node is None:
            continue
        for reply in by_parent[top.id]:
            child = build(reply)
            if child is not None and not child.deleted:
                node.replies.append(child)
        if node.deleted and not node.replies:
            continue
        out.append(node)
    return out
