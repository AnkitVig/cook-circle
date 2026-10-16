'use server';

import { redirect } from 'next/navigation';

import type { OtpState } from '@/lib/form-state';
import { handleOtp } from '@/lib/otp';

/** Staff email-code sign-in. After the code verifies, staff must still pass TOTP (aal2). */
export async function staffOtpAction(_prev: OtpState, formData: FormData): Promise<OtpState> {
  const next = await handleOtp('staff', formData);
  if (next === null) redirect('/admin/mfa');
  return next;
}
