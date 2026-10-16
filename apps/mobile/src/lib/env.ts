/**
 * Publishable configuration only. EXPO_PUBLIC_* values are bundled into the app, so secrets
 * (service keys, API secrets) must never use this prefix (D-091, constitution XI).
 */
export const env = {
  apiUrl: process.env.EXPO_PUBLIC_API_URL ?? 'http://127.0.0.1:8000',
  supabaseUrl: process.env.EXPO_PUBLIC_SUPABASE_URL ?? 'http://127.0.0.1:54321',
  supabaseKey: process.env.EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? '',
  googleWebClientId: process.env.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID,
  googleIosClientId: process.env.EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID,
  webBaseUrl: process.env.EXPO_PUBLIC_WEB_BASE_URL ?? 'https://cookcircle.app',
  /** Published support/contact page (Apple 1.2, FR-13). */
  supportUrl:
    process.env.EXPO_PUBLIC_SUPPORT_URL ??
    `${process.env.EXPO_PUBLIC_WEB_BASE_URL ?? 'https://cookcircle.app'}/contact`,
};

export const accountsAvailable = env.supabaseKey.length > 0;
