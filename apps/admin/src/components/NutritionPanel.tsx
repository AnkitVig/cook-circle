import type { Nutrition } from '@/lib/types';
import { NUTRIENTS } from '@/lib/types';

const STATUS_LABEL: Record<string, string> = {
  complete: 'Complete',
  partial: 'Partial',
  unknown: 'Unknown',
};

function labelFor(code: string) {
  return NUTRIENTS.find((n) => n.code === code)?.label ?? code;
}

/** A nutrient's display value with its unit, or "—" when unknown (never 0; constitution III). */
export function nutrientText(nutrition: Nutrition | null | undefined, code: string): string {
  const entry = nutrition?.nutrients?.[code];
  if (!entry) return '—';
  const unit = NUTRIENTS.find((n) => n.code === code)?.unit ?? '';
  return `${entry.display} ${unit}`.trim();
}

export function NutritionStatusBadge({ status }: { status: string }) {
  const cls =
    status === 'complete' ? 'badge--on' : status === 'partial' ? 'badge--warn' : 'badge--off';
  return <span className={`badge ${cls}`}>{STATUS_LABEL[status] ?? status}</span>;
}

/**
 * Staff view of a Part 1d snapshot: status, every nutrient ("—" when unknown), missing list,
 * assumptions and sources.
 */
export function NutritionPanel({
  nutrition,
  heading = 'Nutrition per serving',
}: {
  nutrition: Nutrition | null | undefined;
  heading?: string;
}) {
  if (!nutrition) {
    return (
      <section className="card stack" aria-label={heading}>
        <h3>{heading}</h3>
        <p className="muted">Not computed yet.</p>
      </section>
    );
  }
  return (
    <section className="card stack" aria-label={heading}>
      <div className="switch-row__head">
        <h3>{heading}</h3>
        <NutritionStatusBadge status={nutrition.status} />
        {nutrition.grams ? <span className="muted">{nutrition.grams} g per serving</span> : null}
      </div>
      <div className="table-wrap">
        <table>
          <caption className="visually-hidden">{heading}</caption>
          <thead>
            <tr>
              <th scope="col">Nutrient</th>
              <th scope="col">Amount</th>
            </tr>
          </thead>
          <tbody>
            {NUTRIENTS.map((n) => (
              <tr key={n.code}>
                <th scope="row">{n.label}</th>
                <td>{nutrientText(nutrition, n.code)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {nutrition.missing.length ? (
        <p>
          <span className="label">Missing: </span>
          {nutrition.missing.map(labelFor).join(', ')}
        </p>
      ) : null}
      {nutrition.assumptions.length ? (
        <div>
          <p className="label">Assumptions</p>
          <ul>
            {nutrition.assumptions.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {nutrition.sources.length ? (
        <p className="hint">
          Sources: {nutrition.sources.map((s) => `${s.provider} ${s.version}`).join(', ')}
        </p>
      ) : null}
    </section>
  );
}
