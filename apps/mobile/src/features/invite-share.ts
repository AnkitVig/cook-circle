import { Share } from 'react-native';

import { env } from '@/lib/env';

/** A full invite URL from the server's `/join/{token}` path. The token is shown only once. */
export function inviteUrl(path: string): string {
  return `${env.webBaseUrl.replace(/\/$/, '')}${path}`;
}

export async function shareInvite(message: string, path: string): Promise<void> {
  const url = inviteUrl(path);
  await Share.share({ message: `${message}\n${url}`, url });
}
