import * as AppleAuthentication from 'expo-apple-authentication';
import * as Crypto from 'expo-crypto';
import { Platform } from 'react-native';

import { env } from './env';
import { supabase } from './supabase';

/**
 * Sign-in methods (D-020): native Apple, native Google (only when configured) and a 6-digit
 * email code. No passwords, no web-view OAuth. Tokens are stored by supabase-js in SecureStore
 * (lib/secure-storage.ts). Nothing here logs tokens, emails or names.
 */

export type SignInResult = { ok: true; fullName?: string | null } | { ok: false; cancelled: true };

export const googleConfigured = Boolean(env.googleWebClientId);

export async function appleAvailable(): Promise<boolean> {
  if (Platform.OS !== 'ios') return false;
  try {
    return await AppleAuthentication.isAvailableAsync();
  } catch {
    return false;
  }
}

export async function signInWithApple(): Promise<SignInResult> {
  // Apple gets the SHA-256 of the nonce; Supabase gets the raw value and checks it matches.
  const rawNonce = Crypto.randomUUID();
  const hashedNonce = await Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256, rawNonce);
  let credential: AppleAuthentication.AppleAuthenticationCredential;
  try {
    credential = await AppleAuthentication.signInAsync({
      requestedScopes: [
        AppleAuthentication.AppleAuthenticationScope.FULL_NAME,
        AppleAuthentication.AppleAuthenticationScope.EMAIL,
      ],
      nonce: hashedNonce,
    });
  } catch (e) {
    if ((e as { code?: string }).code === 'ERR_REQUEST_CANCELED')
      return { ok: false, cancelled: true };
    throw e;
  }
  if (!credential.identityToken) throw new Error('apple_no_token');
  const { error } = await supabase.auth.signInWithIdToken({
    provider: 'apple',
    token: credential.identityToken,
    nonce: rawNonce,
  });
  if (error) throw error;
  const name = [credential.fullName?.givenName, credential.fullName?.familyName]
    .filter(Boolean)
    .join(' ');
  return { ok: true, fullName: name || null };
}

let googleReady = false;

async function google() {
  // Loaded lazily: the native module only exists in dev/prod builds where Google is configured.
  const mod = await import('@react-native-google-signin/google-signin');
  if (!googleReady) {
    mod.GoogleSignin.configure({
      webClientId: env.googleWebClientId,
      iosClientId: env.googleIosClientId,
    });
    googleReady = true;
  }
  return mod;
}

export async function signInWithGoogle(): Promise<SignInResult> {
  if (!googleConfigured) throw new Error('google_not_configured');
  const { GoogleSignin, isSuccessResponse, isErrorWithCode, statusCodes } = await google();
  try {
    await GoogleSignin.hasPlayServices();
    const response = await GoogleSignin.signIn();
    if (!isSuccessResponse(response)) return { ok: false, cancelled: true };
    const token = response.data.idToken;
    if (!token) throw new Error('google_no_token');
    const { error } = await supabase.auth.signInWithIdToken({ provider: 'google', token });
    if (error) throw error;
    return { ok: true, fullName: response.data.user.name };
  } catch (e) {
    if (isErrorWithCode(e) && e.code === statusCodes.SIGN_IN_CANCELLED) {
      return { ok: false, cancelled: true };
    }
    throw e;
  }
}

export type OtpError = 'invalid_email' | 'rate_limited' | 'invalid_code' | 'expired' | 'unknown';

function classify(error: { status?: number; message?: string; code?: string }): OtpError {
  const msg = `${error.code ?? ''} ${error.message ?? ''}`.toLowerCase();
  if (error.status === 429 || msg.includes('rate') || msg.includes('seconds'))
    return 'rate_limited';
  if (msg.includes('expired')) return 'expired';
  if (msg.includes('invalid') && msg.includes('email')) return 'invalid_email';
  if (msg.includes('token') || msg.includes('otp') || msg.includes('invalid'))
    return 'invalid_code';
  return 'unknown';
}

export async function sendEmailCode(email: string): Promise<OtpError | null> {
  const { error } = await supabase.auth.signInWithOtp({
    email: email.trim(),
    options: { shouldCreateUser: true },
  });
  return error ? classify(error) : null;
}

export async function verifyEmailCode(email: string, token: string): Promise<OtpError | null> {
  const { error } = await supabase.auth.verifyOtp({
    email: email.trim(),
    token: token.trim(),
    type: 'email',
  });
  return error ? classify(error) : null;
}

/** Revokes the refresh token server-side; falls back to a local sign-out when offline. */
export async function signOut(): Promise<void> {
  const { error } = await supabase.auth.signOut();
  if (error) await supabase.auth.signOut({ scope: 'local' });
  if (googleConfigured && googleReady) {
    try {
      const { GoogleSignin } = await google();
      await GoogleSignin.signOut();
    } catch {
      // Not signed in with Google; nothing to do.
    }
  }
}

export const isValidEmail = (email: string) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email.trim());
