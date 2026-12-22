/**
 * "What I'm cooking" cards (spec 020 FR-003, T53). Suggestions come from the household's meal
 * plan; the author removes, adds or renames dishes, and nothing leaves the device until they tap
 * Share. A card states a plan only: it never says anyone ate anything (constitution I).
 * Pure, unit tested.
 */

export type CardWhen = 'tonight' | 'week';
export type Dish = { label: string; recipeId: string | null };

export const MAX_DISHES = 12;
export const MAX_LABEL = 80;

type PlanItem = {
  title: string;
  planned_on: string;
  meal_slot: string;
  status: string;
  recipe_id: string | null;
};

/** Planned (not skipped or already cooked) dishes for tonight or the rest of the week. */
export function suggestionsFromPlan(items: PlanItem[], when: CardWhen, today: string): Dish[] {
  const wanted = items
    .filter((i) => i.status === 'planned')
    .filter((i) =>
      when === 'tonight'
        ? i.planned_on === today && (i.meal_slot === 'dinner' || i.meal_slot === 'lunch')
        : i.planned_on >= today,
    )
    .sort(
      (a, b) => a.planned_on.localeCompare(b.planned_on) || a.meal_slot.localeCompare(b.meal_slot),
    );
  const seen = new Set<string>();
  const out: Dish[] = [];
  for (const i of wanted) {
    const key = i.title.trim().toLowerCase();
    if (!key || seen.has(key)) continue;
    seen.add(key);
    out.push({ label: i.title.trim().slice(0, MAX_LABEL), recipeId: i.recipe_id });
    if (out.length === MAX_DISHES) break;
  }
  return out;
}

/** Add a typed dish; ignores blanks, duplicates (case-insensitive) and anything past the limit. */
export function addDish(dishes: Dish[], label: string, recipeId: string | null = null): Dish[] {
  const clean = label.trim().slice(0, MAX_LABEL);
  if (!clean || dishes.length >= MAX_DISHES) return dishes;
  if (dishes.some((d) => d.label.toLowerCase() === clean.toLowerCase())) return dishes;
  return [...dishes, { label: clean, recipeId }];
}

export function removeDish(dishes: Dish[], index: number): Dish[] {
  return dishes.filter((_, i) => i !== index);
}

export function canShare(dishes: Dish[]): boolean {
  return dishes.length > 0 && dishes.length <= MAX_DISHES;
}

export type Audience =
  { visibility: 'followers' | 'public' } | { visibility: 'circle'; circleId: string };

/** Exactly the confirmed dishes and choices; nothing from the diary or pantry. */
export function cardBody(
  when: CardWhen,
  dishes: Dish[],
  caption: string,
  keepOnProfile: boolean,
  audience: Audience,
) {
  return {
    cook_event_id: null,
    kind: when === 'tonight' ? ('cooking_tonight' as const) : ('cooking_week' as const),
    caption: caption.trim() || null,
    dishes: dishes.map((d) => ({ label: d.label, recipe_id: d.recipeId })),
    keep_on_profile: keepOnProfile,
    visibility: audience.visibility,
    circle_id: audience.visibility === 'circle' ? audience.circleId : null,
  };
}

export function photoBody(mediaId: string, caption: string, audience: Audience) {
  return {
    cook_event_id: null,
    kind: 'photo' as const,
    caption: caption.trim() || null,
    media_ids: [mediaId],
    visibility: audience.visibility,
    circle_id: audience.visibility === 'circle' ? audience.circleId : null,
  };
}

/** Hours left before a card leaves feeds, rounded up; null when it doesn't expire. */
export function hoursLeft(
  expiresAt: string | null | undefined,
  now: Date = new Date(),
): number | null {
  if (!expiresAt) return null;
  const ms = new Date(expiresAt).getTime() - now.getTime();
  return ms <= 0 ? 0 : Math.ceil(ms / 3_600_000);
}
