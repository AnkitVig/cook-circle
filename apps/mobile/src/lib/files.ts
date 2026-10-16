import { File, Paths } from 'expo-file-system';
import * as Sharing from 'expo-sharing';

import { accountsAvailable, env } from './env';
import { supabase } from './supabase';

/**
 * Downloads an authenticated binary (shopping-list PDF, data export) to the app's cache,
 * hands it to the share sheet, then deletes the local copy so personal files don't linger
 * on the device (D-183). Binary downloads go straight to a file, which the generated JSON
 * client can't do; the URL path still comes from the API contract.
 */
export async function downloadAndShare(
  path: string,
  filename: string,
  mimeType: string,
  dialogTitle: string,
): Promise<void> {
  const headers: Record<string, string> = {};
  if (accountsAvailable) {
    const { data } = await supabase.auth.getSession();
    const token = data.session?.access_token;
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  const target = new File(Paths.cache, filename);
  const file = await File.downloadFileAsync(`${env.apiUrl}${path}`, target, {
    headers,
    idempotent: true,
  });
  try {
    if (await Sharing.isAvailableAsync()) {
      await Sharing.shareAsync(file.uri, { mimeType, dialogTitle });
    }
  } finally {
    try {
      file.delete();
    } catch {
      // Already gone.
    }
  }
}
