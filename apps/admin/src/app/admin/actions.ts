'use server';

import { redirect } from 'next/navigation';

import { createSupabase } from '@/lib/supabase/server';

/** Signs the staff member out of this browser and clears the httpOnly session cookies. */
export async function staffSignOutAction(): Promise<void> {
  const supabase = await createSupabase('staff');
  if (supabase) await supabase.auth.signOut({ scope: 'local' });
  redirect('/admin/sign-in');
}
