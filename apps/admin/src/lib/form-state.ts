/** Serializable states returned by server actions to client forms. */

export type ActionResult = {
  ok?: boolean;
  message?: string;
  /** Problem title from the API or a validation message. */
  error?: string;
};

export type OtpState = {
  step: 'email' | 'code';
  email?: string;
  notice?: string;
  error?: string;
};

export const initialOtpState: OtpState = { step: 'email' };

export type MfaState = {
  step: 'start' | 'verify';
  factorId?: string;
  qrCode?: string;
  secret?: string;
  error?: string;
};
