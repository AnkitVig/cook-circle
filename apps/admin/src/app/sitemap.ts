import type { MetadataRoute } from 'next';

import { siteUrl } from '@/lib/env';
import { listPublishedRecipes } from '@/lib/public-recipe';

// Built per request (cached API read underneath), so the list never freezes at build time.
export const dynamic = 'force-dynamic';

/** Public pages plus every published, reviewed recipe. Drafts stay out (they're noindex). */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const base = siteUrl();
  const recipes = await listPublishedRecipes();
  return [
    { url: `${base}/`, changeFrequency: 'weekly', priority: 1 },
    { url: `${base}/legal/privacy`, changeFrequency: 'monthly', priority: 0.3 },
    { url: `${base}/legal/terms`, changeFrequency: 'monthly', priority: 0.3 },
    ...recipes
      .filter((r) => r.review_state === 'reviewed')
      .map((r) => ({
        url: `${base}/r/${encodeURIComponent(r.slug)}`,
        changeFrequency: 'weekly' as const,
        priority: 0.7,
      })),
  ];
}
