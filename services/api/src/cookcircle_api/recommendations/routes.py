"""Recommendations API (FR-05, FR-06, D-055)."""

import hashlib
import json
import uuid
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import not_found
from cookcircle_api.common.ops import emit, utcnow
from cookcircle_api.common.ratelimit import enforce
from cookcircle_api.common.switches import is_enabled
from cookcircle_api.identity.service import current_consents, load_preferences
from cookcircle_api.intake.models import SavedRecipe
from cookcircle_api.ml.predict import vectorize
from cookcircle_api.ml.registry import active_model
from cookcircle_api.recommendations import engine as e
from cookcircle_api.recommendations.data import (
    build_context,
    load_pantry,
    load_profile_basics,
    load_signals,
    load_world,
)
from cookcircle_api.recommendations.models import (
    RecipeHide,
    RecommendationFeedback,
    RecommendationImpression,
    RecommendationSession,
)
from cookcircle_api.recommendations.taste import apply_taste_updates

router = APIRouter(prefix="/v1", tags=["recommendations"])

REASONS = {
    "pantry": "reason.usesYourPantry",
    "use_soon": "reason.useSoon",
    "because_you_cooked": "reason.becauseYouCooked",
    "taste": "reason.taste",
    "trending": "reason.trending",
    "quick": "reason.quick",
    "fresh": "reason.new",
    "explore": "reason.explore",
    "catalog": "reason.catalog",
}


class RecommendationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: e.Mode = "allow_missing"
    servings: int | None = Field(default=None, ge=1, le=24)
    time_available: int | None = Field(default=None, ge=5, le=480)
    meal_type: Literal["breakfast", "lunch", "dinner", "snack"] | None = None
    cuisine: Literal["indian", "american", "canadian"] | None = None


class IngredientRef(BaseModel):
    id: uuid.UUID
    name: str


class CoverageOut(BaseModel):
    have: int = Field(description="In the kitchen in a known, sufficient amount")
    in_kitchen: int = Field(description="Present at home, including amounts to check")
    total: int
    missing: list[IngredientRef]
    check_amount: list[IngredientRef]
    use_soon: list[IngredientRef]


class Reason(BaseModel):
    key: str
    params: dict[str, str]


class NutritionBrief(BaseModel):
    kcal: str | None
    protein_g: str | None


class Card(BaseModel):
    impression_id: uuid.UUID
    recipe_id: uuid.UUID
    version_id: uuid.UUID
    slug: str
    title: str
    emoji: str | None
    cuisine: str
    minutes: int
    servings: int
    spice: int
    review_state: str
    coverage: CoverageOut
    nutrition: NutritionBrief | None
    reason: Reason
    notes: list[str]
    saved: bool


class RowOut(BaseModel):
    key: str
    title_key: str
    params: dict[str, str]
    items: list[Card]


class RecommendationsOut(BaseModel):
    session_id: uuid.UUID
    ranking_mode: str
    policy_version: str
    personalized: bool
    eligible_count: int
    today: list[Card]
    rows: list[RowOut]


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipe_id: uuid.UUID
    action: Literal["open", "dwell", "save", "unsave", "skip", "hide"]
    impression_id: uuid.UUID | None = None
    reason: Literal["not_interested", "dont_like_ingredient", "too_long", "too_spicy", "other"] | None = None


class FeedbackOut(BaseModel):
    id: uuid.UUID
    action: str


def _context_hash(body: RecommendationRequest, revision: int, catalog_version: str) -> str:
    raw = json.dumps({"b": body.model_dump(), "r": revision, "c": catalog_version}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


@router.post("/recommendations", operation_id="getRecommendations")
async def get_recommendations(ctx: CtxDep, body: RecommendationRequest) -> RecommendationsOut:
    await enforce(ctx.session, "recommendations", str(ctx.user_id))
    country, tz = await load_profile_basics(ctx.session, ctx.user_id)
    now_local = datetime.now(tz)
    midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    household_servings = (
        await ctx.session.execute(
            text("select default_servings from app.households where id = :h"), {"h": ctx.household_id}
        )
    ).scalar_one()

    prefs = await load_preferences(ctx.session, ctx.user_id)
    world, catalog_version = await load_world(ctx.session, ctx.household_id, country)
    pantry, revision = await load_pantry(ctx.session, ctx.household_id, utcnow())
    exploration = await is_enabled(ctx.session, "recommendations.exploration.enabled")
    uctx = await build_context(
        ctx.session,
        ctx.user_id,
        prefs,
        now_local=now_local,
        mode=body.mode,
        servings=body.servings or household_servings,
        time_available=body.time_available,
        meal_type=body.meal_type,
        cuisine=body.cuisine,
        country=country,
        exploration_enabled=exploration,
    )
    signals = await load_signals(ctx.session, ctx.user_id, ctx.household_id, midnight)

    session_row = RecommendationSession(
        user_id=ctx.user_id,
        household_id=ctx.household_id,
        mode=body.mode,
        context=body.model_dump(),
        context_hash=_context_hash(body, revision, catalog_version),
        pantry_revision=revision,
        catalog_version=catalog_version,
        policy_version=e.POLICY_VERSION,
        ranking_mode="personalized" if uctx.personalization else "deterministic",
        expires_at=utcnow() + timedelta(hours=2),
    )
    ctx.session.add(session_row)
    await ctx.session.flush()
    seed = int.from_bytes(session_row.id.bytes[:4], "big")
    result = e.recommend(uctx, world, pantry, signals, seed=seed)
    shadow = await _apply_learned_ranker(ctx, result, uctx)
    session_row.ranking_mode = result.ranking_mode

    names = {i: info.name for i, info in world.ingredients.items()}

    def refs(ids: Iterable[object]) -> list[IngredientRef]:
        return [IngredientRef(id=uuid.UUID(str(i)), name=names.get(uuid.UUID(str(i)), "")) for i in ids]

    async def card(s: e.Scored, row_key: str, rank: int) -> Card:
        impression = RecommendationImpression(
            session_id=session_row.id,
            user_id=ctx.user_id,
            recipe_id=s.doc.recipe_id,
            recipe_version_id=s.doc.version_id,
            row_key=row_key,
            rank=rank,
            source=str(s.facts["source"]),
            score=s.score,
            features={k: v for k, v in s.features.items()},
            propensity=s.propensity,
            explanation_facts={k: v for k, v in s.facts.items()},
            shadow_score=shadow.get(id(s)),
        )
        ctx.session.add(impression)
        await ctx.session.flush()
        return _card(s, impression.id, refs, signals.saved, world)

    today = [await card(s, "today", i) for i, s in enumerate(result.today)]
    rows = []
    for row in result.rows:
        items = [await card(s, row.key, i) for i, s in enumerate(row.items)]
        params = dict(row.params)
        if "cuisine" in params:
            params["cuisine_key"] = f"cuisine.{params['cuisine']}"
        rows.append(RowOut(key=row.key, title_key=row.title_key, params=params, items=items))

    await emit(
        ctx.session,
        "recommendation.session_created",
        {
            "session_id": str(session_row.id),
            "mode": body.mode,
            "candidate_count": result.eligible_count,
            "ranking_mode": result.ranking_mode,
        },
        user_id=ctx.user_id,
    )
    return RecommendationsOut(
        session_id=session_row.id,
        ranking_mode=result.ranking_mode,
        policy_version=e.POLICY_VERSION,
        personalized=uctx.personalization,
        eligible_count=result.eligible_count,
        today=today,
        rows=rows,
    )


async def _apply_learned_ranker(ctx: CtxDep, result: e.Result, uctx: e.UserContext) -> dict[int, float]:
    """Learned ranker (D-051): logs shadow scores; re-ranks Today only when promoted and enabled.

    It only reorders the already-eligible list (D-050). The exploration slot keeps its place.
    """
    switches = {k: await is_enabled(ctx.session, k) for k in ("ml.ranker.enabled", "ml.ranker.shadow")}
    if not (switches["ml.ranker.enabled"] or switches["ml.ranker.shadow"]) or not uctx.personalization:
        return {}
    active = await active_model(ctx.session)
    if active is None:
        return {}
    scores: dict[int, float] = {}
    for item in [*result.today, *(s for row in result.rows for s in row.items)]:
        scores[id(item)] = round(active.model.predict(vectorize(item.features)), 4)
    if switches["ml.ranker.enabled"] and active.status == "promoted":
        explore = [s for s in result.today if s.facts.get("source") == "explore"]
        ranked = sorted(
            (s for s in result.today if s not in explore), key=lambda s: scores[id(s)], reverse=True
        )
        result.today = ranked + explore
        result.ranking_mode = f"learned:{active.version}"
    return scores


def _count(facts: dict[str, object], key: str) -> int:
    value = facts.get(key, 0)
    return value if isinstance(value, int) else 0


def _ids(facts: dict[str, object], key: str) -> list[str]:
    value = facts.get(key) or []
    return [str(v) for v in value] if isinstance(value, list) else []


def _card(
    s: e.Scored,
    impression_id: uuid.UUID,
    refs: Callable[[Iterable[object]], list[IngredientRef]],
    saved: set[uuid.UUID],
    world: e.World,
) -> Card:
    facts = s.facts
    source = str(facts["source"])
    params: dict[str, str] = {}
    if source in ("pantry", "catalog") and facts.get("uses"):
        params["ingredients"] = ", ".join(r.name.lower() for r in refs(_ids(facts, "uses"))[:3])
        source = "pantry" if source == "pantry" or len(_ids(facts, "uses")) >= 2 else source
    if source == "use_soon":
        params["ingredients"] = ", ".join(r.name.lower() for r in refs(_ids(facts, "use_soon"))[:2])
    if source == "because_you_cooked" and facts.get("because_of"):
        recent = next((d for d in world.recipes if str(d.recipe_id) == facts["because_of"]), None)
        params["recipe"] = recent.title if recent else ""
    if source in ("quick",):
        params["minutes"] = str(s.doc.minutes)
    if source in ("taste", "catalog"):
        params["cuisine_key"] = f"cuisine.{s.doc.cuisine}"
    key = REASONS[source]
    if source == "catalog" and facts.get("cuisine_match"):
        key = "reason.cuisineFavourite"
    notes = []
    if facts.get("halal_note"):
        notes.append("halal_meat")
    n = s.doc.nutrition
    return Card(
        impression_id=impression_id,
        recipe_id=s.doc.recipe_id,
        version_id=s.doc.version_id,
        slug=s.doc.slug,
        title=s.doc.title,
        emoji=s.doc.emoji,
        cuisine=s.doc.cuisine,
        minutes=s.doc.minutes,
        servings=s.doc.servings,
        spice=s.doc.spice,
        review_state=s.doc.review_state,
        coverage=CoverageOut(
            have=_count(facts, "have_count"),
            in_kitchen=_count(facts, "have_count") + _count(facts, "check_count"),
            total=max(_count(facts, "total_count"), 1),
            missing=refs(_ids(facts, "missing")),
            check_amount=refs(_ids(facts, "check_amount")),
            use_soon=refs(_ids(facts, "use_soon")),
        ),
        nutrition=NutritionBrief(
            kcal=str(n.kcal) if n and n.kcal is not None else None,
            protein_g=str(n.protein_g) if n and n.protein_g is not None else None,
        )
        if n
        else None,
        reason=Reason(key=key, params=params),
        notes=notes,
        saved=s.doc.recipe_id in saved,
    )


@router.post("/recommendations/feedback", operation_id="sendRecommendationFeedback", status_code=201)
async def feedback(ctx: CtxDep, body: FeedbackIn) -> FeedbackOut:
    """Save / skip-today / hide / open signals (FR-06). Swipe and buttons both call this."""
    visible = (
        await ctx.session.execute(text("select app.can_view_recipe(:r)"), {"r": body.recipe_id})
    ).scalar_one()
    if not visible:
        raise not_found("Recipe")
    row = RecommendationFeedback(
        impression_id=body.impression_id,
        user_id=ctx.user_id,
        household_id=ctx.household_id,
        recipe_id=body.recipe_id,
        action=body.action,
        reason=body.reason,
    )
    ctx.session.add(row)
    if body.action == "save":
        await ctx.session.execute(
            insert(SavedRecipe).values(user_id=ctx.user_id, recipe_id=body.recipe_id).on_conflict_do_nothing()
        )
    elif body.action == "unsave":
        await ctx.session.execute(
            delete(SavedRecipe).where(
                SavedRecipe.user_id == ctx.user_id, SavedRecipe.recipe_id == body.recipe_id
            )
        )
    elif body.action == "hide":
        await ctx.session.execute(
            insert(RecipeHide)
            .values(user_id=ctx.user_id, recipe_id=body.recipe_id, reason=body.reason)
            .on_conflict_do_nothing()
        )
    await ctx.session.flush()
    consents = await current_consents(ctx.session, ctx.user_id)
    if consents["personalization"]:
        await apply_taste_updates(ctx.session, ctx.household_id, body.recipe_id, body.action)
    await emit(
        ctx.session,
        "recommendation.feedback",
        {
            "impression_id": str(body.impression_id) if body.impression_id else None,
            "action": body.action,
            "reason_code": body.reason,
        },
        user_id=ctx.user_id,
    )
    return FeedbackOut(id=row.id, action=row.action)


@router.post(
    "/recommendations/feedback/{feedback_id}/undo", operation_id="undoRecommendationFeedback", status_code=204
)
async def undo_feedback(ctx: CtxDep, feedback_id: uuid.UUID) -> Response:
    """Undo keeps history and reverses the effect (FR-06): un-skip, un-hide, un-save."""
    original = await ctx.session.get(RecommendationFeedback, feedback_id)
    if original is None or original.user_id != ctx.user_id:
        raise not_found("Feedback")
    ctx.session.add(
        RecommendationFeedback(
            user_id=ctx.user_id,
            household_id=ctx.household_id,
            recipe_id=original.recipe_id,
            action="undo",
            reverses_id=original.id,
        )
    )
    if original.action == "hide":
        await ctx.session.execute(
            delete(RecipeHide).where(
                RecipeHide.user_id == ctx.user_id, RecipeHide.recipe_id == original.recipe_id
            )
        )
    elif original.action == "save":
        await ctx.session.execute(
            delete(SavedRecipe).where(
                SavedRecipe.user_id == ctx.user_id, SavedRecipe.recipe_id == original.recipe_id
            )
        )
    return Response(status_code=204)


class SavedOut(BaseModel):
    recipe_id: uuid.UUID
    slug: str
    title: str
    emoji: str | None
    cuisine: str
    minutes: int
    saved_at: datetime
    available: bool


@router.get("/me/saved-recipes", operation_id="listSavedRecipes")
async def saved_recipes(ctx: CtxDep) -> list[SavedOut]:
    rows = (
        await ctx.session.execute(
            select(SavedRecipe.recipe_id, SavedRecipe.saved_at)
            .where(SavedRecipe.user_id == ctx.user_id)
            .order_by(SavedRecipe.saved_at.desc())
        )
    ).all()
    out = []
    for r in rows:
        detail = (
            await ctx.session.execute(
                text(
                    "select r.slug, r.status, v.title, v.emoji, v.cuisine, v.time_minutes from app.recipes r"
                    " join app.recipe_versions v on v.id = r.current_version_id where r.id = :r"
                ),
                {"r": r.recipe_id},
            )
        ).first()
        if detail is None:
            continue
        out.append(
            SavedOut(
                recipe_id=r.recipe_id,
                slug=detail.slug,
                title=detail.title,
                emoji=detail.emoji,
                cuisine=detail.cuisine,
                minutes=detail.time_minutes,
                saved_at=r.saved_at,
                available=detail.status == "published",
            )
        )
    return out
