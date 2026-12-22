"""Posting a cook, reactions, comments and tags (E12-T03, E12-T04; gap 8, D-060).

- A post is an explicit projection of one household cook. Only an active member of the cook's
  household may post it, checked at posting time under a membership lock (T28).
- `show_macros` defaults to false; when true the post copies the recipe version's per-serving
  estimate. Nothing comes from intake, targets or the pantry (T27, T36).
- Tagged household members appear only after accepting; declining or leaving the household
  removes the tag for every viewer (T29).
- Counters are updated by the worker from outbox events, never in this transaction (D-062).
- Share kinds (spec 020): `photo` (needs a photo), `cooking_tonight` / `cooking_week` (1-12
  author-confirmed dishes; leave feeds after 24 h / 7 d unless kept). None carries a household,
  cook, recipe projection or macros. Any kind may go to a circle the author belongs to (T53-T55).
"""

import json
import uuid
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Header, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.common.ops import emit
from cookcircle_api.moderation.service import flag_watchlist
from cookcircle_api.pantry.service import require_active_membership
from cookcircle_api.social import schemas as s
from cookcircle_api.social.common import (
    CIRCLES,
    Attested,
    PostingOn,
    SocialOn,
    SocialWrite,
    check_switches,
    ensure_can_post,
    my_profile,
)
from cookcircle_api.social.service import (
    author_out,
    comment_tree,
    interactable_post,
    load_posts,
    macro_snapshot_from,
)

router = APIRouter(prefix="/v1", tags=["social"], dependencies=[SocialOn])

IdempotencyKey = Annotated[str | None, Header(description="Required; retries with the same key replay")]


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "Post not found")


async def _macros_for_version(ctx: CtxDep, version_id: uuid.UUID | None) -> dict[str, Any] | None:
    if version_id is None:
        return None
    snapshot = (
        await ctx.session.execute(
            text("select nutrition_snapshot from app.recipe_versions where id = :v"), {"v": version_id}
        )
    ).scalar_one_or_none()
    return macro_snapshot_from(snapshot)


async def _check_media(ctx: CtxDep, media_ids: list[uuid.UUID]) -> None:
    if len(set(media_ids)) != len(media_ids):
        raise ApiError(422, "invalid_media", "Each photo can be added once")
    if not media_ids:
        return
    found = (
        await ctx.session.execute(
            text(
                "select count(*) from app.media_assets where id = any(:ids) and owner_user_id = :u"
                " and scan_state = 'published'"
            ),
            {"ids": media_ids, "u": ctx.user_id},
        )
    ).scalar_one()
    if found != len(media_ids):
        raise ApiError(422, "invalid_media", "Use your own photos that have finished processing")


async def _cook_projection(ctx: CtxDep, cook_event_id: uuid.UUID) -> Any:
    access = (
        await ctx.session.execute(text("select app.cook_event_access(:c)"), {"c": cook_event_id})
    ).scalar_one()
    if access == "none":
        raise ApiError(404, "not_found", "Cook not found")
    if access != "member":
        raise ApiError(403, "not_a_member", "Only members of the household that cooked this can post it")
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
    cook = (
        await ctx.session.execute(
            text("select recipe_version_id, status from app.cook_events where id = :c"),
            {"c": cook_event_id},
        )
    ).first()
    if cook is None:
        raise ApiError(403, "not_a_member", "Only members of the household that cooked this can post it")
    if cook.status != "confirmed":
        raise ApiError(409, "cook_undone", "This cook was undone")
    return cook


def _food_update_caption(caption: str | None) -> str:
    result = (caption or "").strip()
    if not result:
        raise ApiError(422, "food_update_caption_required", "Write a note to share a food update")
    return result


def _food_update_scope(visibility: s.Audience | None, show_macros: bool | None) -> None:
    if visibility in ("public", "circle") or show_macros:
        raise ApiError(
            422, "invalid_food_update_scope", "Food updates are for followers and include no diary data"
        )


SHARE_KINDS = {"photo", "cooking_tonight", "cooking_week"}
EXPIRY = {"cooking_tonight": timedelta(hours=24), "cooking_week": timedelta(days=7)}


def _kind_fields_error(detail: str) -> ApiError:
    return ApiError(422, "invalid_kind_fields", detail)


def post_kind(body: s.PostIn) -> str:
    kind = body.kind or ("cook" if body.cook_event_id is not None else "food_update")
    if (kind == "cook") != (body.cook_event_id is not None):
        raise _kind_fields_error("Only a cook post refers to a cook")
    if kind != "cook" and (body.show_macros or body.tag_user_ids):
        raise _kind_fields_error("Only cook posts can show recipe estimates or tag household members")
    if kind in EXPIRY:
        if not body.dishes:
            raise ApiError(422, "dishes_required", "Add at least one dish")
    elif body.dishes or body.keep_on_profile:
        raise _kind_fields_error("Only cooking cards list dishes")
    if kind == "photo" and not body.media_ids:
        raise ApiError(422, "photo_required", "Add a photo of what you made")
    if (body.visibility == "circle") != (body.circle_id is not None):
        raise _kind_fields_error("Choose a circle to share with")
    if body.visibility == "circle" and body.tag_user_ids:
        # Tagged people outside the circle could not read the post (review N2).
        raise _kind_fields_error("Tags are not available on circle posts")
    return kind


async def _check_circle(ctx: CtxDep, circle_id: uuid.UUID | None) -> None:
    if circle_id is None:
        return
    await check_switches(ctx.session, CIRCLES)
    member = (
        await ctx.session.execute(text("select app.is_circle_member(:c)"), {"c": circle_id})
    ).scalar_one()
    if not member:
        raise ApiError(403, "not_circle_member", "You can share only to circles you belong to")


async def _check_dishes(ctx: CtxDep, dishes: list[s.DishIn]) -> list[tuple[str, uuid.UUID | None]]:
    out: list[tuple[str, uuid.UUID | None]] = []
    for dish in dishes:
        label = dish.label.strip()
        if not label:
            raise ApiError(422, "invalid_dish", "Each dish needs a name")
        if dish.recipe_id is not None:
            ok = (
                await ctx.session.execute(text("select app.can_view_recipe(:r)"), {"r": dish.recipe_id})
            ).scalar_one()
            if not ok:
                raise ApiError(422, "invalid_dish", "That recipe isn't available")
        out.append((label, dish.recipe_id))
    return out


async def _create(ctx: CtxDep, body: s.PostIn) -> uuid.UUID:
    await my_profile(ctx.session, ctx.user_id)
    await ensure_can_post(ctx.session, ctx.user_id)
    kind = post_kind(body)
    await _check_circle(ctx, body.circle_id)
    dishes = await _check_dishes(ctx, body.dishes)
    caption = body.caption
    household = None
    recipe_version = None
    tag_ids = list(dict.fromkeys(body.tag_user_ids))
    expires = None if body.keep_on_profile else EXPIRY.get(kind)
    if kind == "food_update":
        _food_update_scope(body.visibility, body.show_macros)
        caption = _food_update_caption(caption)
    elif kind in SHARE_KINDS:
        caption = (caption or "").strip() or None
    else:
        assert body.cook_event_id is not None  # post_kind: a cook post always has its cook
        cook = await _cook_projection(ctx, body.cook_event_id)
        household = ctx.household_id
        recipe_version = cook.recipe_version_id
    await _check_media(ctx, body.media_ids)
    for uid in tag_ids:
        ok = (
            await ctx.session.execute(
                text(
                    "select app.is_active_member(:u, :h) and not app.is_blocked_between(:u, :me)"
                    " and exists (select 1 from app.public_profiles where user_id = :u)"
                ),
                {"u": uid, "h": household, "me": ctx.user_id},
            )
        ).scalar_one()
        if uid == ctx.user_id or not ok:
            raise ApiError(
                422, "invalid_tag", "You can tag members of this household who have a public profile"
            )
    macro = await _macros_for_version(ctx, recipe_version) if body.show_macros else None
    post_id = uuid.uuid4()
    await ctx.session.execute(
        text(
            "insert into app.public_activities (id, author_id, household_id, cook_event_id, recipe_version_id,"
            " caption, visibility, show_macros, macro_snapshot, is_food_update, kind, circle_id, expires_at)"
            " values (:id, :me, :h, :c, :v, :cap, :vis, :sm, cast(:ms as jsonb), :food_update, :kind, :circle,"
            " case when cast(:exp as integer) is null then null"
            "      else now() + make_interval(secs => cast(:exp as integer)) end)"
        ),
        {
            "id": post_id,
            "me": ctx.user_id,
            "h": household,
            "c": body.cook_event_id,
            "v": recipe_version,
            "cap": caption,
            "vis": body.visibility,
            "sm": body.show_macros,
            "ms": None if macro is None else _json(macro),
            "food_update": kind == "food_update",
            "kind": kind,
            "circle": body.circle_id,
            "exp": None if expires is None else int(expires.total_seconds()),
        },
    )
    for position, (label, recipe_id) in enumerate(dishes):
        await ctx.session.execute(
            text(
                "insert into app.activity_dishes (activity_id, position, label, recipe_id) values (:a, :p, :l, :r)"
            ),
            {"a": post_id, "p": position, "l": label, "r": recipe_id},
        )
    for position, media_id in enumerate(body.media_ids):
        await ctx.session.execute(
            text(
                "insert into app.public_activity_media (activity_id, media_asset_id, position) values (:a, :m, :p)"
            ),
            {"a": post_id, "m": media_id, "p": position},
        )
    for uid in tag_ids:
        await ctx.session.execute(
            text("insert into app.activity_tags (activity_id, tagged_user_id) values (:a, :u)"),
            {"a": post_id, "u": uid},
        )
        await emit(
            ctx.session,
            "social.tagged",
            {"activity_id": str(post_id), "actor_id": str(ctx.user_id), "target_id": str(uid)},
        )
    await flag_watchlist(
        ctx.session, "post", post_id, ctx.user_id, " ".join([caption or "", *(d[0] for d in dishes)])
    )
    await emit(
        ctx.session, "social.post_created", {"activity_id": str(post_id), "actor_id": str(ctx.user_id)}
    )
    return post_id


def _json(value: Any) -> str:
    return json.dumps(value, default=str)


@router.post(
    "/posts",
    operation_id="createPost",
    status_code=201,
    response_model=s.PostOut,
    dependencies=[PostingOn, Attested, SocialWrite],
)
async def create_post(ctx: CtxDep, body: s.PostIn, idempotency_key: IdempotencyKey = None) -> JSONResponse:
    """Share a household cook or an explicit follower-only food update."""

    async def handler() -> tuple[int, Any]:
        post_id = await _create(ctx, body)
        return 201, (await load_posts(ctx.session, ctx.user_id, [post_id]))[0]

    return await run_idempotent(
        ctx.session, ctx.user_id, "social.post", idempotency_key, body.model_dump(mode="json"), handler
    )


@router.get("/posts/{post_id}", operation_id="getPost")
async def get_post(ctx: CtxDep, post_id: uuid.UUID) -> s.PostOut:
    posts = await load_posts(ctx.session, ctx.user_id, [post_id])
    if not posts:
        raise _not_found()
    post = posts[0]
    if not post.is_mine:
        await interactable_post(ctx.session, ctx.user_id, post_id)
    return post


async def _own_post(ctx: CtxDep, post_id: uuid.UUID) -> Any:
    row = (
        await ctx.session.execute(
            text(
                "select id, status, recipe_version_id, is_food_update, kind, visibility from app.public_activities"
                " where id = :p and author_id = :me"
                " for update"
            ),
            {"p": post_id, "me": ctx.user_id},
        )
    ).first()
    if row is None or row.status == "deleted":
        raise _not_found()
    return row


@router.patch("/posts/{post_id}", operation_id="updatePost", dependencies=[SocialWrite])
async def update_post(ctx: CtxDep, post_id: uuid.UUID, body: s.PostPatch) -> s.PostOut:
    """Visibility changes take effect immediately: feeds are computed on read (gap 8: 60 s)."""
    row = await _own_post(ctx, post_id)
    sets: dict[str, Any] = {}
    if row.is_food_update:
        _food_update_scope(body.visibility, body.show_macros)
    if body.show_macros and row.kind != "cook":
        raise _kind_fields_error("Only cook posts can show recipe estimates")
    if (
        body.visibility is not None
        and "circle" in (body.visibility, row.visibility)
        and body.visibility != row.visibility
    ):
        raise _kind_fields_error("A post can't move into or out of a circle; share it again instead")
    if "caption" in body.model_fields_set:
        sets["caption"] = _food_update_caption(body.caption) if row.is_food_update else body.caption
    if body.visibility is not None:
        sets["visibility"] = body.visibility
    if body.show_macros is not None:
        sets["show_macros"] = body.show_macros
        macro = await _macros_for_version(ctx, row.recipe_version_id) if body.show_macros else None
        sets["macro_snapshot"] = None if macro is None else _json(macro)
    if sets:
        assignments = ", ".join(
            f"{k} = cast(:{k} as jsonb)" if k == "macro_snapshot" else f"{k} = :{k}" for k in sets
        )
        await ctx.session.execute(
            text(f"update app.public_activities set {assignments}, edited_at = now() where id = :p"),  # noqa: S608
            {**sets, "p": post_id},
        )
        if "caption" in sets:
            await flag_watchlist(ctx.session, "post", post_id, ctx.user_id, sets["caption"])
    return (await load_posts(ctx.session, ctx.user_id, [post_id]))[0]


@router.delete("/posts/{post_id}", operation_id="deletePost", status_code=204)
async def delete_post(ctx: CtxDep, post_id: uuid.UUID) -> Response:
    await _own_post(ctx, post_id)
    await ctx.session.execute(
        text("update app.public_activities set status = 'deleted', deleted_at = now() where id = :p"),
        {"p": post_id},
    )
    await ctx.session.execute(text("delete from app.activity_tags where activity_id = :p"), {"p": post_id})
    return Response(status_code=204)


# ---- reactions ----------------------------------------------------------------------------


@router.put("/posts/{post_id}/reaction", operation_id="react", status_code=204, dependencies=[SocialWrite])
async def react(ctx: CtxDep, post_id: uuid.UUID, body: s.ReactionIn) -> Response:
    """One reaction per person per post; changing the kind replaces it."""
    await my_profile(ctx.session, ctx.user_id)
    await interactable_post(ctx.session, ctx.user_id, post_id)
    inserted = (
        await ctx.session.execute(
            text(
                "insert into app.activity_reactions (activity_id, user_id, kind) values (:a, :me, :k)"
                " on conflict (activity_id, user_id) do update set kind = excluded.kind"
                " returning (xmax = 0) as inserted"
            ),
            {"a": post_id, "me": ctx.user_id, "k": body.kind},
        )
    ).scalar_one()
    if inserted:
        await emit(
            ctx.session,
            "social.reaction_changed",
            {"activity_id": str(post_id), "actor_id": str(ctx.user_id), "added": True},
        )
    return Response(status_code=204)


@router.delete("/posts/{post_id}/reaction", operation_id="unreact", status_code=204)
async def unreact(ctx: CtxDep, post_id: uuid.UUID) -> Response:
    result = await ctx.session.execute(
        text("delete from app.activity_reactions where activity_id = :a and user_id = :me"),
        {"a": post_id, "me": ctx.user_id},
    )
    if result.rowcount:  # type: ignore[attr-defined]
        await emit(
            ctx.session,
            "social.reaction_changed",
            {"activity_id": str(post_id), "actor_id": str(ctx.user_id), "added": False},
        )
    return Response(status_code=204)


# ---- comments -----------------------------------------------------------------------------

COMMENTS_SQL = """
select c.id, c.parent_id, c.author_id, c.body, c.status, c.created_at,
       p.handle::text as handle, p.display_name, p.avatar_media_id, p.verified_kind,
       (c.author_id is not null and c.author_id <> :me and (app.is_blocked_between(c.author_id, :me)
         or exists (select 1 from app.mutes m where m.muter_id = :me and m.muted_id = c.author_id))) as hidden
from app.activity_comments c
left join app.public_profiles p on p.user_id = c.author_id
where c.activity_id = :a
order by c.created_at, c.id
"""


@router.get("/posts/{post_id}/comments", operation_id="listComments")
async def list_comments(ctx: CtxDep, post_id: uuid.UUID) -> list[s.CommentOut]:
    if not await load_posts(ctx.session, ctx.user_id, [post_id]):
        raise _not_found()
    rows = (await ctx.session.execute(text(COMMENTS_SQL), {"a": post_id, "me": ctx.user_id})).all()
    hidden = {r.author_id for r in rows if r.hidden}
    return comment_tree(list(rows), ctx.user_id, hidden)


async def _comment(ctx: CtxDep, post_id: uuid.UUID, body: s.CommentIn) -> s.CommentOut:
    await my_profile(ctx.session, ctx.user_id)
    await ensure_can_post(ctx.session, ctx.user_id)
    post = await interactable_post(ctx.session, ctx.user_id, post_id)
    parent_author = None
    if body.parent_id is not None:
        parent = (
            await ctx.session.execute(
                text(
                    "select activity_id, parent_id, status, author_id from app.activity_comments where id = :c"
                ),
                {"c": body.parent_id},
            )
        ).first()
        if parent is None or parent.activity_id != post_id or parent.status == "deleted":
            raise ApiError(422, "invalid_parent", "You can only reply to a comment on this post")
        if parent.parent_id is not None:
            raise ApiError(422, "invalid_parent", "Replies are one level deep")
        parent_author = parent.author_id
    comment_id = uuid.uuid4()
    await ctx.session.execute(
        text(
            "insert into app.activity_comments (id, activity_id, author_id, parent_id, body)"
            " values (:id, :a, :me, :p, :b)"
        ),
        {"id": comment_id, "a": post_id, "me": ctx.user_id, "p": body.parent_id, "b": body.body},
    )
    await emit(
        ctx.session,
        "social.comment_changed",
        {
            "activity_id": str(post_id),
            "comment_id": str(comment_id),
            "actor_id": str(ctx.user_id),
            "created": True,
            "post_author_id": str(post.author_id),
            "parent_author_id": str(parent_author) if parent_author else None,
        },
    )
    await flag_watchlist(ctx.session, "comment", comment_id, ctx.user_id, body.body)
    author = (
        await ctx.session.execute(
            text(
                "select handle::text as handle, display_name, avatar_media_id, verified_kind"
                " from app.public_profiles where user_id = :u"
            ),
            {"u": ctx.user_id},
        )
    ).one()
    created = (
        await ctx.session.execute(
            text("select created_at from app.activity_comments where id = :c"), {"c": comment_id}
        )
    ).scalar_one()
    return s.CommentOut(
        id=comment_id,
        author=author_out(author),
        body=body.body,
        deleted=False,
        display=None,
        is_mine=True,
        created_at=created,
    )


@router.post(
    "/posts/{post_id}/comments",
    operation_id="createComment",
    status_code=201,
    response_model=s.CommentOut,
    dependencies=[PostingOn, Attested, SocialWrite],
)
async def create_comment(
    ctx: CtxDep, post_id: uuid.UUID, body: s.CommentIn, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    async def handler() -> tuple[int, Any]:
        return 201, await _comment(ctx, post_id, body)

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"social.comment:{post_id}",
        idempotency_key,
        body.model_dump(mode="json"),
        handler,
    )


@router.delete("/comments/{comment_id}", operation_id="deleteComment", status_code=204)
async def delete_comment(ctx: CtxDep, comment_id: uuid.UUID) -> Response:
    """The comment's author or the post's author can delete it; replies stay under a tombstone."""
    row = (
        await ctx.session.execute(
            text(
                "select c.activity_id, c.author_id, c.status, a.author_id as post_author"
                " from app.activity_comments c join app.public_activities a on a.id = c.activity_id"
                " where c.id = :c"
            ),
            {"c": comment_id},
        )
    ).first()
    if row is None or row.status == "deleted" or ctx.user_id not in (row.author_id, row.post_author):
        raise ApiError(404, "not_found", "Comment not found")
    await ctx.session.execute(
        text(
            "update app.activity_comments set status = 'deleted', body = null, deleted_at = now() where id = :c"
        ),
        {"c": comment_id},
    )
    await emit(
        ctx.session,
        "social.comment_changed",
        {"activity_id": str(row.activity_id), "comment_id": str(comment_id), "created": False},
    )
    return Response(status_code=204)


# ---- tags ---------------------------------------------------------------------------------


@router.get("/me/tag-requests", operation_id="listTagRequests")
async def list_tag_requests(ctx: CtxDep) -> list[s.TagRequestOut]:
    rows = (
        await ctx.session.execute(
            text(
                "select t.activity_id, t.created_at, p.handle::text as handle, p.display_name, p.avatar_media_id,"
                " p.verified_kind from app.activity_tags t"
                " join app.public_activities a on a.id = t.activity_id and a.status = 'active'"
                " join app.public_profiles p on p.user_id = a.author_id"
                " where t.tagged_user_id = :me and t.status = 'pending' order by t.created_at desc"
            ),
            {"me": ctx.user_id},
        )
    ).all()
    return [
        s.TagRequestOut(post_id=r.activity_id, author=author_out(r), created_at=r.created_at) for r in rows
    ]


async def _decide_tag(ctx: CtxDep, post_id: uuid.UUID, status: str) -> None:
    row = (
        await ctx.session.execute(
            text(
                "select t.status, a.household_id from app.activity_tags t"
                " join app.public_activities a on a.id = t.activity_id"
                " where t.activity_id = :a and t.tagged_user_id = :me"
            ),
            {"a": post_id, "me": ctx.user_id},
        )
    ).first()
    if row is None:
        raise ApiError(404, "not_found", "Tag not found")
    if status == "accepted":
        await my_profile(ctx.session, ctx.user_id)
        member = (
            await ctx.session.execute(
                text("select app.is_active_member(:me, :h)"), {"me": ctx.user_id, "h": row.household_id}
            )
        ).scalar_one()
        if not member:
            raise ApiError(403, "not_a_member", "You're no longer in the household that cooked this")
    await ctx.session.execute(
        text(
            "update app.activity_tags set status = :s, decided_at = now()"
            " where activity_id = :a and tagged_user_id = :me"
        ),
        {"s": status, "a": post_id, "me": ctx.user_id},
    )


@router.post("/posts/{post_id}/tag/accept", operation_id="acceptTag", status_code=204)
async def accept_tag(ctx: CtxDep, post_id: uuid.UUID) -> Response:
    await _decide_tag(ctx, post_id, "accepted")
    return Response(status_code=204)


@router.post("/posts/{post_id}/tag/decline", operation_id="declineTag", status_code=204)
async def decline_tag(ctx: CtxDep, post_id: uuid.UUID) -> Response:
    """Declining (or later removing yourself) hides the tag from every viewer (T29)."""
    await _decide_tag(ctx, post_id, "declined")
    return Response(status_code=204)
