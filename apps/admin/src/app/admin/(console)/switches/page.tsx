import type { Metadata } from 'next';

import { ProblemAlert } from '@/components/Alerts';
import { staffApi } from '@/lib/staff';

import { setSwitchAction } from './actions';
import { SwitchControl } from './SwitchControl';

export const metadata: Metadata = { title: 'Kill switches' };

type Switch = {
  key: string;
  enabled: boolean;
  default: boolean;
  reason: string | null;
  updated_at: string | null;
};

function onOff(v: boolean) {
  return <span className={`badge ${v ? 'badge--on' : 'badge--off'}`}>{v ? 'On' : 'Off'}</span>;
}

export default async function SwitchesPage() {
  const result = await staffApi<Switch[]>('/v1/admin/switches');

  return (
    <div className="stack">
      <h1>Kill switches</h1>
      <p className="prose muted">
        Switches turn whole features on or off for every user (D-041). Changes take effect within
        about 30 seconds and are audited. Later-cycle features default to off.
      </p>
      {!result.ok ? (
        <ProblemAlert problem={result.problem} context="Couldn't load switches" />
      ) : (
        <ul className="stack" role="list" aria-label="Feature switches">
          {result.data.map((s) => (
            <li key={s.key} className="card switch-row">
              <div className="switch-row__head">
                <h2 className="switch-row__key">{s.key}</h2>
                <span>Current: {onOff(s.enabled)}</span>
                <span>Default: {onOff(s.default)}</span>
                {s.enabled !== s.default ? (
                  <span className="badge badge--warn">Overridden</span>
                ) : null}
              </div>
              {s.reason ? (
                <p className="muted">
                  Last reason: “{s.reason}”
                  {s.updated_at
                    ? ` (${new Date(s.updated_at).toISOString().replace('T', ' ').slice(0, 16)} UTC)`
                    : ''}
                </p>
              ) : null}
              <SwitchControl switchKey={s.key} enabled={s.enabled} action={setSwitchAction} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
