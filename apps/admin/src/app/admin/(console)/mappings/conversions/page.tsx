import type { Metadata } from 'next';
import Link from 'next/link';

import { ProblemAlert } from '@/components/Alerts';
import { RoleRequired } from '@/components/RoleRequired';
import { seg } from '@/lib/api';
import { getStaffRoles, hasRole, isUuid, staffApi } from '@/lib/staff';
import type { IngredientDetail } from '@/lib/types';

import { searchIngredientsForReviewAction, setConversionAction } from '../actions';
import { ConversionForm, IngredientChooser } from '../ConversionControls';

export const metadata: Metadata = { title: 'Unit conversions' };

export default async function ConversionsPage({
  searchParams,
}: PageProps<'/admin/mappings/conversions'>) {
  if (!hasRole(await getStaffRoles(), 'nutrition_reviewer')) {
    return <RoleRequired role="nutrition_reviewer" what="edit unit conversions" />;
  }
  const raw = (await searchParams).ingredient;
  const ingredientId = isUuid(raw) ? raw : null;
  const detail = ingredientId
    ? await staffApi<IngredientDetail>(`/v1/ingredients/${seg(ingredientId)}`)
    : null;

  return (
    <div className="stack">
      <p>
        <Link href="/admin/mappings">← Mapping review</Link>
      </p>
      <h1>Unit conversions</h1>
      <p className="prose muted">
        Conversions turn recipe units (cups, pieces, tablespoons) into grams. Without a reviewed
        conversion the amount stays unknown and nutrition is partial; we never guess.
      </p>
      <div className="card narrow">
        <IngredientChooser search={searchIngredientsForReviewAction} />
      </div>

      {detail && !detail.ok ? (
        <ProblemAlert problem={detail.problem} context="Couldn't load the ingredient" />
      ) : null}
      {detail?.ok ? (
        <section className="stack" aria-labelledby="ing-title">
          <h2 id="ing-title">
            {detail.data.emoji ? `${detail.data.emoji} ` : ''}
            {detail.data.name} <span className="hint mono">{detail.data.slug}</span>
          </h2>
          <p>
            Mapped food:{' '}
            {detail.data.nutrition_food ? (
              <>
                <strong>{detail.data.nutrition_food.description}</strong>{' '}
                <span className="hint">
                  {detail.data.nutrition_food.provider} {detail.data.nutrition_food.data_version}
                </span>
              </>
            ) : (
              <span className="badge badge--warn">no reviewed mapping</span>
            )}
          </p>
          <div className="table-wrap">
            <table>
              <caption>Current conversions</caption>
              <thead>
                <tr>
                  <th scope="col">Unit</th>
                  <th scope="col">State</th>
                  <th scope="col">Grams</th>
                  <th scope="col">Edible fraction</th>
                  <th scope="col">Source</th>
                </tr>
              </thead>
              <tbody>
                {detail.data.conversions.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="muted">
                      No conversions yet.
                    </td>
                  </tr>
                ) : (
                  detail.data.conversions.map((c) => (
                    <tr key={`${c.unit}-${c.food_state}`}>
                      <th scope="row">{c.unit}</th>
                      <td>{c.food_state}</td>
                      <td>{c.grams}</td>
                      <td>{c.edible_fraction}</td>
                      <td>{c.source}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
          <ConversionForm
            ingredientId={detail.data.id}
            defaultUnit={detail.data.default_unit}
            action={setConversionAction}
          />
        </section>
      ) : null}
    </div>
  );
}
