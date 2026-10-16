import type { Card } from 'api-client';

import { getIngredient } from '@/domain/catalog';
import type { Recommendation } from '@/domain/recommend';
import { briefParts } from '@/lib/nutrition-format';

import type { CardModel } from './recipe-card';
import {
  coverageCounts,
  isDraft,
  reasonText,
  shortList,
  type Exists,
  type Translate,
} from './recs-format';

/** API card → view model. Counts come from the server (D-150); nothing is recomputed. */
export function cardFromApi(card: Card, t: Translate, exists: Exists): CardModel {
  const { atHome, total } = coverageCounts(card.coverage);
  const missing = card.coverage.missing.map((m) => m.name);
  const check = card.coverage.check_amount.map((m) => m.name);
  return {
    key: card.impression_id,
    recipeId: card.recipe_id,
    title: card.title,
    emoji: card.emoji ?? '🍽️',
    cuisine: card.cuisine,
    minutes: card.minutes,
    servings: card.servings,
    atHome,
    total,
    confirmed: missing.length === 0 && check.length === 0 && card.coverage.have >= total,
    missing: missing.length ? shortList(missing) : '',
    checkAmount: check.length ? shortList(check, 2) : '',
    reason: reasonText(card.reason, t, exists),
    nutrition: briefParts(card.nutrition, t('recipe.protein').toLowerCase()),
    draft: isDraft(card.review_state),
    notes: card.notes,
    saved: card.saved,
  };
}

const names = (ids: string[]) => ids.map((id) => getIngredient(id).name);

/** Device recommendation → view model (guest mode). Device recipes carry no nutrition yet. */
export function cardFromGuest(rec: Recommendation, t: Translate): CardModel {
  const total = rec.coverage.length;
  const atHome = total - rec.missing.length;
  const reason =
    rec.uses.length > 0
      ? t('today.uses', { list: shortList(names(rec.uses)) })
      : rec.cuisineMatch
        ? t('today.matchesCuisine', { cuisine: t(`cuisine.${rec.recipe.cuisine}`) })
        : null;
  return {
    key: rec.recipe.id,
    recipeId: rec.recipe.id,
    title: rec.recipe.name,
    emoji: rec.recipe.emoji,
    cuisine: rec.recipe.cuisine,
    minutes: rec.recipe.minutes,
    servings: rec.servings,
    atHome,
    total,
    confirmed: atHome === total && rec.checkAmount.length === 0,
    missing: rec.missing.length ? shortList(names(rec.missing.map((m) => m.ingredientId))) : '',
    checkAmount: rec.checkAmount.length
      ? shortList(names(rec.checkAmount.map((m) => m.ingredientId)), 2)
      : '',
    reason,
    nutrition: [],
    draft: true,
    notes: rec.compatibility.notes,
  };
}
