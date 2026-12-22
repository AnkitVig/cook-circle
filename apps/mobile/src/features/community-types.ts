/**
 * Typed view of the API's community post (services/api social/schemas.py `PostOut`).
 *
 * The server serializes posts with a wrap `model_serializer` (to drop the `macros` key when
 * the author didn't opt in), which makes FastAPI publish `PostOut` as an untyped object, so
 * the generated client has `{ [key: string]: unknown }`. Until the API declares the schema
 * explicitly, this mirror is applied at the data boundary only (D-201). Keep it in sync.
 */
export type Author = {
  handle: string;
  display_name: string;
  avatar_media_id: string | null;
  verified_kind: string | null;
};

export type Post = {
  id: string;
  author: Author;
  caption: string | null;
  visibility: 'followers' | 'public' | 'circle';
  is_food_update?: boolean;
  /** Spec 020: what kind of share this is. Older servers omit it. */
  kind?: 'cook' | 'food_update' | 'photo' | 'cooking_tonight' | 'cooking_week';
  circle?: { id: string; name: string } | null;
  dishes?: { label: string; recipe: { recipe_id: string; title: string } | null }[];
  /** Cooking cards leave feeds at this time unless kept on the profile. */
  expires_at?: string | null;
  recipe: { recipe_id: string; title: string; emoji: string | null; community: boolean } | null;
  media: { id: string; variants: Record<string, unknown> }[];
  tags: Author[];
  counts: { reactions: number; comments: number };
  my_reaction: 'like' | 'yum' | 'want_to_cook' | null;
  is_mine: boolean;
  moderation_state?: 'hidden_by_moderation' | 'held_for_review' | null;
  created_at: string;
  edited_at: string | null;
  /** Present only when the author opted in for this post (T27). */
  macros?: {
    basis: 'per_serving_recipe_estimate';
    label: string;
    energy_kcal: string | null;
    protein_g: string | null;
    carb_g: string | null;
    fat_g: string | null;
  };
};

export type FeedPage = {
  items: Post[];
  next_cursor: string | null;
  cooked_this_week?: Post[] | null;
};
