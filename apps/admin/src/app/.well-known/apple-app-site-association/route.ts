import { appleTeamId, MOBILE_APP_ID } from '@/lib/env';

// Read APPLE_TEAM_ID at request time, not at build time.
export const dynamic = 'force-dynamic';

/** iOS Universal Links for /invite/* and /r/* (D-031). 404 until APPLE_TEAM_ID is set. */
export function GET() {
  const team = appleTeamId();
  if (!team) return new Response('Not found', { status: 404 });
  const appID = `${team}.${MOBILE_APP_ID}`;
  return Response.json(
    {
      applinks: {
        details: [
          {
            appIDs: [appID],
            components: [
              { '/': '/invite/*', comment: 'Household invites' },
              { '/': '/r/*', comment: 'Shared recipes' },
            ],
          },
        ],
      },
    },
    { headers: { 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=3600' } },
  );
}
