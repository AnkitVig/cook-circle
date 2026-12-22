/**
 * Community display rules (E12–E15). Pure, unit tested.
 */

// ---- Feed pagination (T41) ------------------------------------------------------------------

/**
 * Flattens keyset pages into one list without duplicates. A post can appear on two pages when
 * new posts arrive between requests, or in both the feed and "Cooked this week"; the first
 * occurrence wins so the order never jumps.
 */
export function mergePages<T extends { id: string }>(pages: { items: T[] }[]): T[] {
  const seen = new Set<string>();
  const out: T[] = [];
  for (const page of pages) {
    for (const item of page.items) {
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      out.push(item);
    }
  }
  return out;
}

/** "Cooked this week" suggestions that aren't already in the feed. */
export function coldStart<T extends { id: string }>(
  feed: T[],
  cooked: T[] | null | undefined,
): T[] {
  const ids = new Set(feed.map((p) => p.id));
  return (cooked ?? []).filter((p) => !ids.has(p.id));
}

// ---- Macros on posts (T27, gap 8) -----------------------------------------------------------

type Macros = {
  energy_kcal: string | null;
  protein_g: string | null;
  carb_g: string | null;
  fat_g: string | null;
} | null;

/**
 * Macros are shown only when the author opted in for that post, which the API expresses by
 * including the `macros` key at all. They are the recipe's per-serving estimate, never what
 * anyone ate, and unknown values stay "—".
 */
export function visibleMacros(post: { macros?: Macros }): NonNullable<Macros> | null {
  const m = post.macros;
  if (!m) return null;
  const any = [m.energy_kcal, m.protein_g, m.carb_g, m.fat_g].some(
    (v) => v !== null && v !== undefined && v !== '',
  );
  return any ? m : null;
}

// ---- Reports (FR-13, Apple 1.2) -------------------------------------------------------------

export type ReportTarget = 'post' | 'comment' | 'profile' | 'recipe' | 'message';
export type ApiReportReason =
  | 'spam'
  | 'harassment'
  | 'hate'
  | 'nudity'
  | 'violence'
  | 'eating_disorder'
  | 'self_harm'
  | 'impersonation'
  | 'copyright'
  | 'csam'
  | 'misinformation'
  | 'other';

/** The reasons offered in the report sheet, in display order, with the API reason each sends. */
export const REPORT_CHOICES: { id: string; reason: ApiReportReason; urgent?: boolean }[] = [
  { id: 'harassment', reason: 'harassment' },
  { id: 'hate', reason: 'hate' },
  { id: 'eating_disorder', reason: 'eating_disorder', urgent: true },
  { id: 'self_harm', reason: 'self_harm', urgent: true },
  { id: 'impersonation', reason: 'impersonation' },
  { id: 'spam', reason: 'spam' },
  { id: 'nudity', reason: 'nudity' },
  { id: 'violence', reason: 'violence' },
  { id: 'child_safety', reason: 'csam', urgent: true },
  { id: 'copyright', reason: 'copyright' },
  { id: 'misinformation', reason: 'misinformation' },
  { id: 'other', reason: 'other' },
];

/** Reasons that make sense for each surface (a profile can't be "copyright" of a photo, etc.). */
export function reportChoicesFor(target: ReportTarget) {
  if (target === 'profile') {
    return REPORT_CHOICES.filter((c) => !['copyright', 'misinformation'].includes(c.id));
  }
  return REPORT_CHOICES;
}

/** Generic `/v1/reports` body. Chat messages use the chat endpoint instead (D-193). */
export function reportBody(
  target: Exclude<ReportTarget, 'message'>,
  targetId: string,
  choiceId: string,
  details: string,
): {
  target_type: Exclude<ReportTarget, 'message'>;
  target_id: string;
  reason: ApiReportReason;
  details: string | null;
} {
  const choice = REPORT_CHOICES.find((c) => c.id === choiceId);
  const trimmed = details.trim();
  return {
    target_type: target,
    target_id: targetId,
    reason: choice?.reason ?? 'other',
    details: trimmed ? trimmed.slice(0, 1000) : null,
  };
}

// ---- Tags (T29) -----------------------------------------------------------------------------

export type TagState = 'pending' | 'accepted' | 'none';

/**
 * Whether I'm tagged on a post: a pending request lives in my tag-request inbox; an accepted
 * tag appears in the post's public `tags`. Declined tags appear nowhere.
 */
export function tagState(
  postId: string,
  myHandle: string | null | undefined,
  postTags: { handle: string }[],
  pendingRequests: { post_id: string }[],
): TagState {
  if (pendingRequests.some((r) => r.post_id === postId)) return 'pending';
  if (myHandle && postTags.some((t) => t.handle === myHandle)) return 'accepted';
  return 'none';
}

// ---- Notifications (E15-T02) ----------------------------------------------------------------

/** i18n key + params for a grouped notification ("Maya and 4 others reacted to your cook"). */
export function notificationText(n: {
  kind: string;
  actors: { display_name: string }[];
  actor_count: number;
}): { key: string; params: Record<string, string | number> } {
  if (n.kind === 'system') return { key: 'notifications.kind_system', params: {} };
  const name = n.actors[0]?.display_name;
  const others = Math.max(0, n.actor_count - 1);
  const verb = `notifications.kind_${n.kind}`;
  if (!name) return { key: `${verb}_someone`, params: {} };
  if (others === 0) return { key: verb, params: { name } };
  return { key: `${verb}_group`, params: { name, count: others } };
}

/** "post:<uuid>" → { type: 'post', id }. */
export function parseObjectRef(ref: string): { type: string; id: string } | null {
  const i = ref.indexOf(':');
  if (i <= 0) return null;
  return { type: ref.slice(0, i), id: ref.slice(i + 1) };
}

// ---- Handles and media ----------------------------------------------------------------------

export const HANDLE_RE = /^[a-z0-9_.]{3,24}$/;

export function normalizeHandle(text: string): string {
  return text.trim().replace(/^@/, '').toLowerCase();
}

/**
 * Picks a public variant at least `width` px wide (or the largest available) from a post's
 * media `variants` ({ sizes: { "320": {...}, "640": {...} } }). Null when nothing is servable.
 */
export function variantSize(
  variants: Record<string, unknown> | null | undefined,
  width: number,
): number | null {
  const sizes = Object.keys(
    ((variants as { sizes?: Record<string, unknown> })?.sizes ?? {}) as object,
  )
    .map(Number)
    .filter((n) => Number.isFinite(n))
    .sort((a, b) => a - b);
  if (sizes.length === 0) return null;
  return sizes.find((s) => s >= width) ?? sizes[sizes.length - 1];
}

/** Recipe visibility tiers for user recipes (D-175). */
export const TIERS = [0, 1, 2] as const;
export type Tier = (typeof TIERS)[number] | 3;
