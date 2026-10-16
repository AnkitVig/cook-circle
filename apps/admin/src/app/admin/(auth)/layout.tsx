import type { Metadata } from 'next';

import { AdminHeader } from '@/components/AdminHeader';
import { createSupabase, verifiedSession } from '@/lib/supabase/server';

export const metadata: Metadata = {
  title: { default: 'Staff sign-in', template: '%s · CookCircle staff' },
  robots: { index: false, follow: false },
};

export default async function AdminAuthLayout({ children }: { children: React.ReactNode }) {
  const supabase = await createSupabase('staff');
  const session = supabase ? await verifiedSession(supabase) : null;
  return (
    <>
      <AdminHeader signedIn={Boolean(session)} email={session?.email} />
      <main id="main" tabIndex={-1}>
        {children}
      </main>
    </>
  );
}
