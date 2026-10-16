const BLOCKER_TEXT: Record<string, string> = {
  version_not_reviewed: 'The version is not reviewed yet',
  rights_missing: 'No content rights record is attached',
  rights_display_not_allowed: 'The content rights do not allow display',
  rights_expired: 'The content rights have expired',
  nutrition_incomplete: 'Nutrition is incomplete — acknowledge partial nutrition to publish anyway',
};

/** Human text for a publish-gate blocker code from the API. */
export function blockerText(code: string): string {
  if (code.startsWith('ingredient_not_reviewed:')) {
    return `Ingredient “${code.slice('ingredient_not_reviewed:'.length)}” is not reviewed`;
  }
  return BLOCKER_TEXT[code] ?? code;
}
