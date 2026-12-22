"""Recommendation engine core (D-055): pure functions, no I/O.

Funnel, as in Netflix/Instagram-style recommenders, with a hard safety layer in front:

1. eligibility   deterministic diet, allergen, exclusion, hide/skip and policy filters (D-050)
2. candidates    tagged sources: pantry, use_soon, because_you_cooked, taste, trending, quick,
                 fresh, explore
3. ranking       PRD §13 base weights + personalization, context, quality, novelty, fatigue
4. re-ranking    maximal-marginal-relevance diversity + Thompson-sampling exploration slot
5. rows          Today top 5 plus titled rows, each with grounded explanation facts

Nothing after stage 1 can add a recipe. Learned models (D-051) may only replace stage 3 scores.
"""

from __future__ import annotations

import math
import random
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Literal

POLICY_VERSION = "recs-2026-10-15"

Mode = Literal["use_what_we_have", "allow_missing"]
MealType = Literal["breakfast", "lunch", "dinner", "snack"]

MAX_MISSING = 3
TOP_N = 5
ROW_SIZE = 10
MAX_ROWS_PER_RECIPE = 3
HALF_LIFE_DAYS = 21.0

# §13 base weights. Unavailable components are dropped and the rest renormalised.
BASE_WEIGHTS = {"pantry": 0.30, "use_soon": 0.20, "macro_fit": 0.25, "taste": 0.15, "time": 0.10}

# Implicit-feedback signal strengths (D-055). Skips are weak and contextual; hides exclude.
SIGNAL = {"cook": 3.0, "save": 2.0, "open": 1.0, "dwell": 0.5, "skip": -0.3, "hide": -3.0, "unsave": -1.0}

ANIMAL = {"beef", "pork", "poultry", "fish", "shellfish"}
DIET_EXCLUDES: dict[str, set[str]] = {
    "none": set(),
    "vegetarian": ANIMAL | {"egg"},
    "eggetarian": set(ANIMAL),
    "vegan": ANIMAL | {"egg", "dairy", "honey"},
    "jain": ANIMAL | {"egg", "honey", "root_veg"},
    "pescatarian": {"beef", "pork", "poultry"},
}
EXCLUSION_TAGS = {"no_beef": {"beef"}, "no_pork": {"pork"}, "halal": {"pork"}}
BLOCKING_ALLERGEN_STATUS = {"contains", "may_contain", "unknown"}
MEAL_BUDGET_SHARE: dict[str, float] = {"breakfast": 0.25, "lunch": 0.35, "dinner": 0.35, "snack": 0.10}


# --------------------------------------------------------------------------------------------
# Inputs


@dataclass(frozen=True)
class IngredientInfo:
    id: uuid.UUID
    name: str
    category: str
    is_staple: bool
    diet_tags: frozenset[str]
    allergens: dict[str, str]  # allergen code -> status


@dataclass(frozen=True)
class RecipeLine:
    ingredient_id: uuid.UUID
    amount: Decimal | None
    unit: str
    optional: bool


@dataclass(frozen=True)
class Nutrition:
    """Per-serving estimate; None = unknown (never 0, constitution III)."""

    kcal: Decimal | None
    protein_g: Decimal | None
    carb_g: Decimal | None
    fat_g: Decimal | None


@dataclass(frozen=True)
class RecipeDoc:
    recipe_id: uuid.UUID
    version_id: uuid.UUID
    slug: str
    title: str
    emoji: str | None
    cuisine: str
    meal_types: frozenset[str]
    categories: frozenset[str]
    minutes: int
    servings: int
    spice: int
    lines: tuple[RecipeLine, ...]
    nutrition: Nutrition | None
    published_at: datetime | None
    review_state: str = "reviewed"

    @property
    def core_ingredients(self) -> frozenset[uuid.UUID]:
        return frozenset(line.ingredient_id for line in self.lines if not line.optional)


@dataclass(frozen=True)
class PantryEntry:
    ingredient_id: uuid.UUID
    quantity: Decimal | None
    unit: str
    use_soon: bool


@dataclass
class Targets:
    mode: Literal["none", "more_protein", "custom"] = "none"
    kcal: Decimal | None = None
    protein_g: Decimal | None = None


@dataclass
class UserContext:
    now: datetime
    mode: Mode = "allow_missing"
    diet_pattern: str = "none"
    exclusions: set[str] = field(default_factory=set)
    allergens: set[str] = field(default_factory=set)  # own + shared by household members
    disliked: set[uuid.UUID] = field(default_factory=set)
    cuisines: list[str] = field(default_factory=list)
    spice_level: int = 1
    servings: int = 2
    time_available: int | None = None
    meal_type: str | None = None
    cuisine_filter: str | None = None
    targets: Targets = field(default_factory=Targets)
    personalization: bool = False
    exploration: bool = True
    country: str = "CA"


@dataclass
class Signals:
    """Household behaviour. Ignored entirely without personalization consent."""

    taste: dict[tuple[str, str], float] = field(default_factory=dict)  # already decayed
    recent_cooks: list[tuple[uuid.UUID, float]] = field(
        default_factory=list
    )  # (recipe, days ago), newest first
    shown_recently: dict[uuid.UUID, int] = field(default_factory=dict)  # last 3 days, no positive action
    hidden: set[uuid.UUID] = field(default_factory=set)
    skipped_today: set[uuid.UUID] = field(default_factory=set)
    saved: set[uuid.UUID] = field(default_factory=set)


@dataclass(frozen=True)
class Popularity:
    impressions: int = 0
    cooks: int = 0
    saves: int = 0
    trending_score: float = 0.0
    distinct_households_7d: int = 0


@dataclass
class World:
    recipes: list[RecipeDoc]
    ingredients: dict[uuid.UUID, IngredientInfo]
    popularity: dict[uuid.UUID, Popularity] = field(default_factory=dict)
    similarity: dict[uuid.UUID, list[tuple[uuid.UUID, float]]] = field(default_factory=dict)


# --------------------------------------------------------------------------------------------
# Outputs


@dataclass
class Scored:
    doc: RecipeDoc
    source: str
    score: float
    features: dict[str, float | None]
    facts: dict[str, object]
    propensity: float | None = None


@dataclass
class Row:
    key: str
    title_key: str
    params: dict[str, str]
    items: list[Scored]


@dataclass
class Result:
    today: list[Scored]
    rows: list[Row]
    ranking_mode: str
    eligible_count: int


# --------------------------------------------------------------------------------------------
# Stage 1: eligibility (deterministic, D-050)


def excluded_tags(ctx: UserContext) -> set[str]:
    tags = set(DIET_EXCLUDES.get(ctx.diet_pattern, set()))
    for ex in ctx.exclusions:
        tags |= EXCLUSION_TAGS.get(ex, set())
    return tags


def block_reasons(doc: RecipeDoc, ctx: UserContext, world: World) -> list[str]:
    tags = excluded_tags(ctx)
    reasons: list[str] = []
    for line in doc.lines:
        info = world.ingredients.get(line.ingredient_id)
        if info is None:
            reasons.append("unknown_ingredient")  # unknown data never passes as compatible
            continue
        if line.optional:
            continue
        for allergen in ctx.allergens:
            if info.allergens.get(allergen) in BLOCKING_ALLERGEN_STATUS:
                reasons.append(f"allergen:{allergen}")
        for tag in info.diet_tags & tags:
            reasons.append(f"diet:{tag}")
        if line.ingredient_id in ctx.disliked:
            reasons.append("disliked")
    return reasons


def is_eligible(doc: RecipeDoc, ctx: UserContext, world: World, signals: Signals) -> bool:
    if doc.recipe_id in signals.hidden or doc.recipe_id in signals.skipped_today:
        return False
    if ctx.cuisine_filter and doc.cuisine != ctx.cuisine_filter:
        return False
    return not block_reasons(doc, ctx, world)


# --------------------------------------------------------------------------------------------
# Coverage (quantity-aware, FR-05)


@dataclass(frozen=True)
class Coverage:
    have: tuple[uuid.UUID, ...]
    check_amount: tuple[uuid.UUID, ...]
    missing: tuple[uuid.UUID, ...]  # includes "short"
    use_soon: tuple[uuid.UUID, ...]

    @property
    def total(self) -> int:
        return len(self.have) + len(self.check_amount) + len(self.missing)


def coverage(doc: RecipeDoc, servings: int, pantry: dict[uuid.UUID, PantryEntry]) -> Coverage:
    have, check, missing, soon = [], [], [], []
    scale = Decimal(servings) / Decimal(doc.servings)
    for line in doc.lines:
        if line.optional:
            continue
        entry = pantry.get(line.ingredient_id)
        if entry is None:
            missing.append(line.ingredient_id)
            continue
        if entry.use_soon:
            soon.append(line.ingredient_id)
        if entry.quantity is None or line.amount is None or entry.unit != line.unit:
            check.append(line.ingredient_id)  # presence alone is not enough stock
        elif entry.quantity >= line.amount * scale:
            have.append(line.ingredient_id)
        else:
            missing.append(line.ingredient_id)
    return Coverage(tuple(have), tuple(check), tuple(missing), tuple(soon))


# --------------------------------------------------------------------------------------------
# Stage 3: features and score


def current_meal_type(now: datetime) -> str:
    hour = now.hour
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 15:
        return "lunch"
    if 15 <= hour < 17:
        return "snack"
    return "dinner"


def _squash(x: float) -> float:
    """Map an unbounded affinity to [0, 1] with 0 -> 0.5."""
    return 0.5 + 0.5 * math.tanh(x / 3.0)


def taste_affinity(doc: RecipeDoc, ctx: UserContext, signals: Signals, world: World) -> float:
    explicit = 1.0 if doc.cuisine in ctx.cuisines else 0.0
    if not ctx.personalization:
        return 0.5 + 0.35 * explicit
    learned = signals.taste.get(("cuisine", doc.cuisine), 0.0)
    learned += sum(signals.taste.get(("category", c), 0.0) for c in doc.categories) / max(
        1, len(doc.categories)
    )
    core = [
        i for i in doc.core_ingredients if not (world.ingredients.get(i) and world.ingredients[i].is_staple)
    ]
    if core:
        learned += 0.5 * sum(signals.taste.get(("ingredient", str(i)), 0.0) for i in core) / len(core)
    for meal in doc.meal_types:
        learned += 0.3 * signals.taste.get(("meal_type", meal), 0.0)
    return _squash(learned + 1.5 * explicit)


def macro_fit(doc: RecipeDoc, ctx: UserContext, meal_type: str) -> float | None:
    """Fit to the caller's own targets; None when nutrition or targets are unknown (disabled)."""
    n = doc.nutrition
    if n is None or ctx.targets.mode == "none":
        return None
    if ctx.targets.mode == "more_protein":
        if n.protein_g is None or n.kcal is None or n.kcal <= 0:
            return None
        per_100 = float(n.protein_g) / float(n.kcal) * 100  # grams protein per 100 kcal
        return max(0.0, min(1.0, per_100 / 8.0))  # ~8 g/100 kcal is protein-rich
    if ctx.targets.kcal is None or n.kcal is None:
        return None
    budget = float(ctx.targets.kcal) * MEAL_BUDGET_SHARE.get(meal_type, 0.3)
    kcal_fit = max(0.0, 1.0 - abs(float(n.kcal) - budget) / budget)
    if ctx.targets.protein_g is not None and n.protein_g is not None and ctx.targets.kcal:
        target_ratio = float(ctx.targets.protein_g) * 4 / float(ctx.targets.kcal)
        recipe_ratio = float(n.protein_g) * 4 / max(1.0, float(n.kcal))
        protein_fit = max(0.0, 1.0 - abs(recipe_ratio - target_ratio) / max(target_ratio, 0.05))
        return 0.6 * kcal_fit + 0.4 * protein_fit
    return kcal_fit


def time_fit(doc: RecipeDoc, ctx: UserContext) -> float:
    if ctx.time_available:
        if doc.minutes <= ctx.time_available:
            return 1.0
        return math.exp(-(doc.minutes - ctx.time_available) / 15.0)
    weekend = ctx.now.weekday() >= 5
    comfortable = 75 if weekend else 40
    return 1.0 if doc.minutes <= comfortable else math.exp(-(doc.minutes - comfortable) / 30.0)


def quality_prior(pop: Popularity, global_rate: float) -> float:
    """Bayesian-smoothed cook rate, normalised so the global average maps to 0.5."""
    m = 20.0
    rate = (pop.cooks + m * global_rate) / (pop.impressions + m) if pop.impressions or global_rate else 0.0
    if global_rate <= 0:
        return 0.5
    return max(0.0, min(1.0, rate / (2 * global_rate)))


def score_candidate(
    doc: RecipeDoc,
    source: str,
    cov: Coverage,
    ctx: UserContext,
    signals: Signals,
    world: World,
    global_rate: float,
    source_strength: float,
    any_use_soon: bool = False,
) -> Scored:
    meal_type = ctx.meal_type or current_meal_type(ctx.now)
    total = max(1, cov.total)
    pantry_score = (len(cov.have) + 0.6 * len(cov.check_amount)) / total
    pantry_use_soon = [i for i in cov.use_soon]
    use_soon_score: float | None = min(1.0, len(pantry_use_soon) / 2.0) if any_use_soon else None
    features: dict[str, float | None] = {
        "pantry": pantry_score,
        "use_soon": use_soon_score,
        "macro_fit": macro_fit(doc, ctx, meal_type),
        "taste": taste_affinity(doc, ctx, signals, world),
        "time": time_fit(doc, ctx),
    }
    available = {k: w for k, w in BASE_WEIGHTS.items() if features[k] is not None}
    weight_sum = sum(available.values())
    base = sum(w * float(features[k] or 0.0) for k, w in available.items()) / weight_sum

    context = 1.0 if meal_type in doc.meal_types else (0.6 if not doc.meal_types else 0.3)
    pop = world.popularity.get(doc.recipe_id, Popularity())
    quality = quality_prior(pop, global_rate)
    days_since_cook = next((d for r, d in signals.recent_cooks if r == doc.recipe_id), None)
    novelty = 1.0 if days_since_cook is None else min(1.0, days_since_cook / 14.0)
    repeat_penalty = 0.0
    if ctx.personalization and days_since_cook is not None:
        repeat_penalty = 0.5 if days_since_cook < 3 else (0.2 if days_since_cook < 7 else 0.0)
    fatigue = 0.06 * min(5, signals.shown_recently.get(doc.recipe_id, 0)) if ctx.personalization else 0.0
    spice_penalty = 0.15 * max(0, doc.spice - ctx.spice_level)
    missing_penalty = (0.08 if ctx.mode == "allow_missing" else 0.2) * len(cov.missing)

    score = (
        base
        + 0.10 * context
        + 0.08 * quality
        + (0.05 * novelty if ctx.personalization else 0.0)
        + 0.10 * source_strength
        - repeat_penalty
        - fatigue
        - spice_penalty
        - missing_penalty
    )
    features.update(
        {
            "context": context,
            "quality": quality,
            "novelty": novelty,
            "repeat_penalty": repeat_penalty,
            "fatigue": fatigue,
            "spice_penalty": spice_penalty,
            "missing_count": float(len(cov.missing)),
            "check_count": float(len(cov.check_amount)),
            "source_strength": source_strength,
            "base": base,
        }
    )
    facts: dict[str, object] = {
        "source": source,
        "uses": [str(i) for i in cov.have + cov.check_amount if not _staple(world, i)],
        "use_soon": [str(i) for i in pantry_use_soon],
        "missing": [str(i) for i in cov.missing],
        "check_amount": [str(i) for i in cov.check_amount],
        "minutes": doc.minutes,
        # Exact counts over every non-optional ingredient (staples included), for the coverage badge.
        "have_count": len(cov.have),
        "check_count": len(cov.check_amount),
        "missing_count": len(cov.missing),
        "total_count": cov.total,
        "cuisine_match": doc.cuisine in ctx.cuisines,
        "protein_g": str(doc.nutrition.protein_g)
        if doc.nutrition and doc.nutrition.protein_g is not None
        else None,
        "halal_note": "halal" in ctx.exclusions
        and any(
            ("beef" in t or "poultry" in t)
            for line in doc.lines
            for t in (
                world.ingredients[line.ingredient_id].diet_tags
                if line.ingredient_id in world.ingredients
                else ()
            )
        ),
    }
    return Scored(doc=doc, source=source, score=round(score, 4), features=features, facts=facts)


def _staple(world: World, ingredient_id: uuid.UUID) -> bool:
    info = world.ingredients.get(ingredient_id)
    return bool(info and info.is_staple)


# --------------------------------------------------------------------------------------------
# Stage 2: candidate sources


def _sources(
    eligible: list[RecipeDoc],
    covs: dict[uuid.UUID, Coverage],
    ctx: UserContext,
    signals: Signals,
    world: World,
) -> dict[uuid.UUID, tuple[str, float, dict[str, str]]]:
    """Best (source, strength, extra facts) per recipe. Every eligible recipe gets at least `catalog`."""
    best: dict[uuid.UUID, tuple[str, float, dict[str, str]]] = {
        d.recipe_id: ("catalog", 0.0, {}) for d in eligible
    }

    def offer(rid: uuid.UUID, source: str, strength: float, extra: dict[str, str] | None = None) -> None:
        if rid in best and strength > best[rid][1]:
            best[rid] = (source, strength, extra or {})

    by_id = {d.recipe_id: d for d in eligible}
    for d in eligible:
        cov = covs[d.recipe_id]
        if cov.total and (len(cov.have) + len(cov.check_amount)) / cov.total >= 0.7:
            offer(d.recipe_id, "pantry", 0.6)
        if cov.use_soon:
            offer(d.recipe_id, "use_soon", 0.7)
        if ctx.time_available and d.minutes <= ctx.time_available:
            offer(d.recipe_id, "quick", 0.3)
        if d.published_at and (ctx.now - d.published_at).days <= 30:
            offer(d.recipe_id, "fresh", 0.2)
        pop = world.popularity.get(d.recipe_id)
        if pop and pop.distinct_households_7d >= 5 and pop.trending_score > 0:  # k-anonymity
            offer(d.recipe_id, "trending", min(0.5, 0.1 + pop.trending_score / 50.0))

    if ctx.personalization:
        for recent_id, days in signals.recent_cooks[:5]:
            for neighbour, sim in world.similarity.get(recent_id, []):
                if neighbour in by_id and neighbour != recent_id:
                    strength = sim * math.pow(0.5, days / HALF_LIFE_DAYS)
                    offer(
                        neighbour, "because_you_cooked", 0.4 + 0.6 * strength, {"because_of": str(recent_id)}
                    )
        for d in eligible:
            if signals.taste.get(("cuisine", d.cuisine), 0.0) > 2.0:
                offer(d.recipe_id, "taste", 0.35)
    return best


# --------------------------------------------------------------------------------------------
# Stage 4: diversity and exploration


def similarity(a: RecipeDoc, b: RecipeDoc) -> float:
    ia, ib = a.core_ingredients, b.core_ingredients
    jaccard = len(ia & ib) / len(ia | ib) if ia | ib else 0.0
    return min(1.0, 0.5 * jaccard + 0.3 * (a.cuisine == b.cuisine) + 0.3 * bool(a.categories & b.categories))


def mmr(items: list[Scored], k: int, lam: float = 0.75) -> list[Scored]:
    """Maximal marginal relevance: trade score against similarity to what is already picked."""
    pool = sorted(items, key=lambda s: s.score, reverse=True)
    picked: list[Scored] = []
    while pool and len(picked) < k:
        best_i, best_val = 0, -math.inf
        for i, cand in enumerate(pool):
            penalty = max((similarity(cand.doc, p.doc) for p in picked), default=0.0)
            value = lam * cand.score - (1 - lam) * penalty
            if value > best_val:
                best_i, best_val = i, value
        picked.append(pool.pop(best_i))
    return picked


def thompson_pick(
    pool: list[Scored], world: World, rng: random.Random, draws: int = 200
) -> tuple[Scored, float] | None:
    """Pick one exploration item by Thompson sampling on Beta(cooks+1, misses+1); estimate its propensity."""
    if not pool:
        return None

    def sample(s: Scored) -> float:
        pop = world.popularity.get(s.doc.recipe_id, Popularity())
        return rng.betavariate(pop.cooks + 1, max(0, pop.impressions - pop.cooks) + 1)

    chosen = max(pool, key=sample)
    wins = sum(1 for _ in range(draws) if max(pool, key=sample) is chosen)
    return chosen, max(1.0 / draws, wins / draws)


# --------------------------------------------------------------------------------------------
# Stage 5: rows and orchestration


def recommend(
    ctx: UserContext,
    world: World,
    pantry: list[PantryEntry],
    signals: Signals | None = None,
    *,
    seed: int = 0,
) -> Result:
    signals = (
        signals
        if ctx.personalization and signals
        else Signals(
            hidden=signals.hidden if signals else set(),
            skipped_today=signals.skipped_today if signals else set(),
            saved=signals.saved if signals else set(),
        )
    )
    pantry_by_ing = {p.ingredient_id: p for p in pantry}
    eligible = [d for d in world.recipes if is_eligible(d, ctx, world, signals)]
    covs = {d.recipe_id: coverage(d, ctx.servings, pantry_by_ing) for d in eligible}
    allowed_missing = 0 if ctx.mode == "use_what_we_have" else MAX_MISSING
    eligible = [d for d in eligible if len(covs[d.recipe_id].missing) <= allowed_missing]

    totals = [p for p in world.popularity.values()]
    impressions = sum(p.impressions for p in totals)
    global_rate = (sum(p.cooks for p in totals) / impressions) if impressions else 0.0

    any_use_soon = any(p.use_soon for p in pantry)
    sources = _sources(eligible, covs, ctx, signals, world)
    scored: list[Scored] = []
    for d in eligible:
        source, strength, extra = sources[d.recipe_id]
        s = score_candidate(
            d,
            source,
            covs[d.recipe_id],
            ctx,
            signals,
            world,
            global_rate,
            strength,
            any_use_soon=any_use_soon,
        )
        s.facts.update(extra)
        scored.append(s)

    rng = random.Random(seed)  # noqa: S311 - exploration sampling, not security
    today = mmr(scored, TOP_N)
    if ctx.personalization and ctx.exploration and len(today) == TOP_N:
        taken = {s.doc.recipe_id for s in today}
        pool = [
            s for s in sorted(scored, key=lambda x: x.score, reverse=True) if s.doc.recipe_id not in taken
        ][:20]
        picked = thompson_pick(pool, world, rng)
        if picked:
            explore, propensity = picked
            explore.propensity = propensity
            explore.facts["source"] = "explore"
            today[-1] = explore
    for s in today:
        if s.propensity is None:
            s.propensity = 1.0

    rows = build_rows(scored, today, ctx, signals, world, covs)
    return Result(
        today=today,
        rows=rows,
        ranking_mode="deterministic" if not ctx.personalization else "personalized",
        eligible_count=len(eligible),
    )


def build_rows(
    scored: list[Scored],
    today: list[Scored],
    ctx: UserContext,
    signals: Signals,
    world: World,
    covs: dict[uuid.UUID, Coverage],
) -> list[Row]:
    by_id = {s.doc.recipe_id: s for s in scored}
    appearances: dict[uuid.UUID, int] = defaultdict(int)
    for s in today:
        appearances[s.doc.recipe_id] += 1

    def take(candidates: list[Scored], minimum: int = 2) -> list[Scored]:
        out: list[Scored] = []
        for s in candidates:
            if appearances[s.doc.recipe_id] >= MAX_ROWS_PER_RECIPE:
                continue
            out.append(s)
            if len(out) == ROW_SIZE:
                break
        if len(out) < minimum:
            return []
        for s in out:
            appearances[s.doc.recipe_id] += 1
        return out

    by_score = sorted(scored, key=lambda s: s.score, reverse=True)
    rows: list[Row] = []
    # Most personal rows first, like Netflix: they claim recipes before the broad rows do.

    def add(key: str, title_key: str, items: list[Scored], params: dict[str, str] | None = None) -> None:
        if items:
            rows.append(Row(key=key, title_key=title_key, params=params or {}, items=items))

    if ctx.personalization and signals.recent_cooks:
        recent_id = signals.recent_cooks[0][0]
        recent = next((d for d in world.recipes if d.recipe_id == recent_id), None)
        neighbours = [
            by_id[n] for n, _ in world.similarity.get(recent_id, []) if n in by_id and n != recent_id
        ]
        if recent:
            add(
                f"because_you_cooked:{recent.slug}",
                "rows.becauseYouCooked",
                take(neighbours),
                {"recipe": recent.title},
            )

    soon = [s for s in by_score if covs[s.doc.recipe_id].use_soon]
    add("use_soon", "rows.useSoon", take(soon))

    full = [s for s in by_score if not covs[s.doc.recipe_id].missing]
    add("cook_with_what_you_have", "rows.cookWithWhatYouHave", take(full))

    quick_limit = ctx.time_available or 25
    add(
        "quick",
        "rows.quick",
        take([s for s in by_score if s.doc.minutes <= quick_limit]),
        {"minutes": str(quick_limit)},
    )

    trending = [
        s
        for s in sorted(
            scored,
            key=lambda s: world.popularity.get(s.doc.recipe_id, Popularity()).trending_score,
            reverse=True,
        )
        if world.popularity.get(s.doc.recipe_id, Popularity()).distinct_households_7d >= 5
    ]
    add("trending", "rows.trending", take(trending), {"country": ctx.country})

    fresh = [s for s in by_score if s.doc.published_at and (ctx.now - s.doc.published_at).days <= 30]
    add("new", "rows.new", take(fresh))

    for cuisine in ("indian", "american", "canadian"):
        if cuisine in ctx.cuisines:
            add(
                f"cuisine:{cuisine}",
                "rows.cuisineFavourite",
                take([s for s in by_score if s.doc.cuisine == cuisine]),
                {"cuisine": cuisine},
            )
    for cuisine in ("indian", "american", "canadian"):
        if cuisine not in ctx.cuisines:
            add(
                f"explore:{cuisine}",
                "rows.exploreCuisine",
                take([s for s in by_score if s.doc.cuisine == cuisine]),
                {"cuisine": cuisine},
            )
    return rows


def decay(weight: float, days: float) -> float:
    return weight * math.pow(0.5, days / HALF_LIFE_DAYS)


def taste_updates(doc: RecipeDoc, action: str, world: World) -> dict[tuple[str, str], float]:
    """How one feedback event moves the household taste profile (before decay)."""
    strength = SIGNAL.get(action, 0.0)
    if strength == 0.0:
        return {}
    updates: dict[tuple[str, str], float] = {("cuisine", doc.cuisine): strength}
    for c in doc.categories:
        updates[("category", c)] = strength * 0.8
    for meal in doc.meal_types:
        updates[("meal_type", meal)] = strength * 0.3
    core = [i for i in doc.core_ingredients if not _staple(world, i)]
    for i in core:
        updates[("ingredient", str(i))] = strength * 0.5 / max(1, len(core)) * 3
    return updates
