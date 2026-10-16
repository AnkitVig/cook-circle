import type { Metadata } from 'next';

import { ProblemAlert } from '@/components/Alerts';
import { staffApi } from '@/lib/staff';

export const metadata: Metadata = { title: 'Dashboard' };

type Health = {
  environment: string;
  integrations: Record<string, boolean>;
  pending_jobs: number;
  dead_jobs: number;
  outbox_backlog: number;
  oldest_outbox_seconds: number | null;
};

const INTEGRATION_LABELS: Record<string, string> = {
  posthog: 'PostHog analytics',
  anthropic: 'Anthropic (AI explanations)',
  expo_push: 'Expo push notifications',
  smtp: 'Email (SMTP)',
  csam_scanning: 'CSAM scanning',
  app_attest: 'Apple App Attest',
  play_integrity: 'Play Integrity',
  revenuecat: 'RevenueCat',
  fdc_api: 'USDA FoodData Central',
  open_food_facts: 'Open Food Facts',
  supabase_admin: 'Supabase admin API',
  sentry: 'Sentry',
};

function formatAge(seconds: number | null): string {
  if (seconds === null) return 'none waiting';
  if (seconds < 60) return `${Math.round(seconds)} s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  return `${(seconds / 3600).toFixed(1)} h`;
}

export default async function DashboardPage() {
  const result = await staffApi<Health>('/v1/admin/health');

  return (
    <div className="stack">
      <h1>Dashboard</h1>
      {!result.ok ? (
        <ProblemAlert problem={result.problem} context="Couldn't load service health" />
      ) : (
        <Health health={result.data} />
      )}
    </div>
  );
}

function Health({ health }: { health: Health }) {
  const integrations = Object.entries(health.integrations).sort(([a], [b]) => a.localeCompare(b));
  const configured = integrations.filter(([, on]) => on).length;
  return (
    <>
      <p>
        Environment: <span className="env-pill">{health.environment}</span>
      </p>

      <section aria-labelledby="queues-title">
        <h2 id="queues-title">Background work</h2>
        <ul className="grid" role="list">
          <li className="card">
            <div className="stat__value">{health.pending_jobs}</div>
            <div className="stat__label">Pending jobs</div>
          </li>
          <li className="card">
            <div className="stat__value">{health.dead_jobs}</div>
            <div className="stat__label">
              Dead jobs{' '}
              {health.dead_jobs > 0 ? (
                <span className="badge badge--warn">Needs attention</span>
              ) : null}
            </div>
          </li>
          <li className="card">
            <div className="stat__value">{health.outbox_backlog}</div>
            <div className="stat__label">
              Outbox backlog (oldest: {formatAge(health.oldest_outbox_seconds)})
            </div>
          </li>
        </ul>
      </section>

      <section aria-labelledby="integrations-title">
        <h2 id="integrations-title">Integrations</h2>
        <p className="muted">
          {configured} of {integrations.length} configured. Unconfigured integrations are disabled
          and fall back to deterministic behaviour.
        </p>
        <div className="table-wrap">
          <table>
            <caption className="visually-hidden">Integration configuration status</caption>
            <thead>
              <tr>
                <th scope="col">Integration</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {integrations.map(([key, on]) => (
                <tr key={key}>
                  <th scope="row">
                    {INTEGRATION_LABELS[key] ?? key} <span className="hint mono">{key}</span>
                  </th>
                  <td>
                    <span className={`badge ${on ? 'badge--on' : 'badge--off'}`}>
                      {on ? 'Configured' : 'Not configured'}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
