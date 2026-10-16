import type { MetadataRoute } from 'next';

import { siteUrl } from '@/lib/env';

// SITE_URL is read at request time, not baked in at build.
export const dynamic = 'force-dynamic';

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [{ userAgent: '*', allow: '/', disallow: ['/admin', '/account', '/invite'] }],
    sitemap: `${siteUrl()}/sitemap.xml`,
  };
}
