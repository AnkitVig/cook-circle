import { androidFingerprints, MOBILE_APP_ID } from '@/lib/env';

// Read the fingerprints at request time, not at build time.
export const dynamic = 'force-dynamic';

/** Android App Links (D-031). 404 until ANDROID_SHA256_CERT_FINGERPRINTS has a valid value. */
export function GET() {
  const fingerprints = androidFingerprints();
  if (fingerprints.length === 0) return new Response('Not found', { status: 404 });
  return Response.json(
    [
      {
        relation: ['delegate_permission/common.handle_all_urls'],
        target: {
          namespace: 'android_app',
          package_name: MOBILE_APP_ID,
          sha256_cert_fingerprints: fingerprints,
        },
      },
    ],
    { headers: { 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=3600' } },
  );
}
