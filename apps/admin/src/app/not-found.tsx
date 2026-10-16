import Link from 'next/link';

import { PublicShell } from '@/components/SiteChrome';

export default function NotFound() {
  return (
    <PublicShell>
      <h1>Page not found</h1>
      <p>
        That page doesn&apos;t exist. Go to the <Link href="/">home page</Link>.
      </p>
    </PublicShell>
  );
}
