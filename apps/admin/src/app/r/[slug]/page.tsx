import type { Metadata } from 'next';
import { headers } from 'next/headers';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { nutrientText } from '@/components/NutritionPanel';
import { PublicShell } from '@/components/SiteChrome';
import { StoreLinks } from '@/components/StoreLinks';
import { siteUrl } from '@/lib/env';
import {
  appDeepLink,
  completeNutrition,
  formatMinutes,
  getPublicRecipe,
} from '@/lib/public-recipe';
import { NUTRIENTS, type RecipeDetail } from '@/lib/types';

const SPICE = ['Mild', 'Medium', 'Hot'];

function describe(recipe: RecipeDetail): string {
  const base =
    recipe.summary ??
    `${recipe.title}: a ${recipe.cuisine} recipe that serves ${recipe.yield_servings}, ready in ${formatMinutes(recipe.time_minutes)}.`;
  return base.slice(0, 300);
}

function isDraft(recipe: RecipeDetail) {
  return recipe.review_state !== 'reviewed';
}

export async function generateMetadata({ params }: PageProps<'/r/[slug]'>): Promise<Metadata> {
  const { slug } = await params;
  const result = await getPublicRecipe(slug);
  if (!result.ok) return { title: 'Recipe', robots: { index: false } };
  const r = result.data;
  const url = `${siteUrl()}/r/${encodeURIComponent(r.slug)}`;
  return {
    title: r.title,
    description: describe(r),
    alternates: { canonical: url },
    // Unreviewed drafts are viewable by link but kept out of search results.
    robots: isDraft(r) ? { index: false, follow: true } : { index: true, follow: true },
    openGraph: {
      type: 'article',
      url,
      title: `${r.emoji ? `${r.emoji} ` : ''}${r.title}`,
      description: describe(r),
      siteName: 'CookCircle',
      locale: 'en_CA',
    },
    twitter: { card: 'summary_large_image', title: r.title, description: describe(r) },
  };
}

/** schema.org/Recipe. Nutrition only when complete, and the description says it's estimated. */
function jsonLd(r: RecipeDetail) {
  const nutrition = completeNutrition(r);
  const data: Record<string, unknown> = {
    '@context': 'https://schema.org',
    '@type': 'Recipe',
    name: r.title,
    description: nutrition
      ? `${describe(r)} Nutrition values are estimates per serving.`
      : describe(r),
    url: `${siteUrl()}/r/${encodeURIComponent(r.slug)}`,
    recipeCuisine: r.cuisine,
    recipeCategory: r.meal_types,
    keywords: r.categories.join(', ') || undefined,
    recipeYield: `${r.yield_servings} servings`,
    totalTime: `PT${r.time_minutes}M`,
    recipeIngredient: r.ingredients.map((i) =>
      [
        i.amount,
        i.amount ? i.unit : null,
        i.name,
        i.preparation_note ? `(${i.preparation_note})` : null,
      ]
        .filter(Boolean)
        .join(' '),
    ),
    recipeInstructions: r.steps.map((text, i) => ({ '@type': 'HowToStep', position: i + 1, text })),
    author: { '@type': 'Organization', name: r.source?.attribution || 'CookCircle' },
    publisher: { '@type': 'Organization', name: 'CookCircle' },
  };
  if (nutrition) {
    const v = (code: string) => {
      const entry = nutrition.nutrients[code];
      return entry ? entry.display : undefined;
    };
    data.nutrition = {
      '@type': 'NutritionInformation',
      servingSize: '1 serving',
      calories: v('energy_kcal') ? `${v('energy_kcal')} kcal` : undefined,
      proteinContent: v('protein_g') ? `${v('protein_g')} g` : undefined,
      carbohydrateContent: v('carb_g') ? `${v('carb_g')} g` : undefined,
      fatContent: v('fat_g') ? `${v('fat_g')} g` : undefined,
      fiberContent: v('fibre_g') ? `${v('fibre_g')} g` : undefined,
      sugarContent: v('sugars_g') ? `${v('sugars_g')} g` : undefined,
      saturatedFatContent: v('sat_fat_g') ? `${v('sat_fat_g')} g` : undefined,
      sodiumContent: v('sodium_mg') ? `${v('sodium_mg')} mg` : undefined,
    };
  }
  // Escape "<" so recipe text can never close the script element.
  return JSON.stringify(data).replace(/</g, '\\u003c');
}

export default async function RecipePage({ params }: PageProps<'/r/[slug]'>) {
  const { slug } = await params;
  const result = await getPublicRecipe(slug);
  if (!result.ok) {
    if (result.problem.status === 410) return <Gone />;
    if (result.problem.status === 404) notFound();
    return (
      <PublicShell>
        <h1>Recipe unavailable</h1>
        <p>We couldn&apos;t load this recipe right now. Please try again in a moment.</p>
      </PublicShell>
    );
  }
  const r = result.data;
  const nutrition = completeNutrition(r);
  const nonce = (await headers()).get('x-nonce') ?? undefined;

  return (
    <PublicShell>
      <script
        type="application/ld+json"
        nonce={nonce}
        // JSON-LD data block; content is JSON.stringify output with "<" escaped.
        dangerouslySetInnerHTML={{ __html: jsonLd(r) }}
      />
      <article className="recipe prose stack" aria-labelledby="recipe-title">
        <header className="stack">
          {isDraft(r) ? <p className="badge badge--warn">Draft, not yet reviewed</p> : null}
          {r.emoji ? (
            <p className="recipe__emoji" aria-hidden="true">
              {r.emoji}
            </p>
          ) : null}
          <h1 id="recipe-title">{r.title}</h1>
          {r.summary ? <p className="lead">{r.summary}</p> : null}
          <ul className="recipe__facts" aria-label="At a glance">
            <li>
              <span className="label">Serves</span> {r.yield_servings}
            </li>
            <li>
              <span className="label">Time</span> {formatMinutes(r.time_minutes)}
            </li>
            <li>
              <span className="label">Cuisine</span> {r.cuisine}
            </li>
            <li>
              <span className="label">Spice</span> {SPICE[r.spice] ?? r.spice}
            </li>
          </ul>
          <div className="actions">
            <a className="button" href={appDeepLink(r.slug)}>
              Cook this in CookCircle
            </a>
          </div>
          <StoreLinks />
        </header>

        <section aria-labelledby="ingredients-title">
          <h2 id="ingredients-title">Ingredients</h2>
          <ul>
            {r.ingredients.map((i, idx) => (
              <li key={`${i.ingredient_id}-${idx}`}>
                {i.amount ? (
                  <strong>
                    {i.amount} {i.unit}
                  </strong>
                ) : null}{' '}
                {i.name}
                {i.preparation_note ? `, ${i.preparation_note}` : ''}
                {i.optional ? <span className="muted"> (optional)</span> : null}
                {!i.amount ? <span className="muted"> (amount to taste)</span> : null}
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="steps-title">
          <h2 id="steps-title">Method</h2>
          <ol>
            {r.steps.map((s, idx) => (
              <li key={idx}>{s}</li>
            ))}
          </ol>
        </section>

        <section aria-labelledby="nutrition-title">
          <h2 id="nutrition-title">Nutrition per serving</h2>
          {nutrition ? (
            <>
              <p className="hint">Estimated from reviewed food data. Values are rounded.</p>
              <div className="table-wrap">
                <table>
                  <caption className="visually-hidden">Estimated nutrition per serving</caption>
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
            </>
          ) : (
            <p className="muted">
              Nutrition information for this recipe is incomplete, so we don&apos;t show estimates
              for it yet.
            </p>
          )}
        </section>

        <footer className="hint stack">
          {r.source ? (
            <p>
              Recipe: {r.source.attribution || r.source.owner}
              {r.source.source_url && /^https?:\/\//i.test(r.source.source_url) ? (
                <>
                  {' '}
                  (
                  <a href={r.source.source_url} rel="noopener noreferrer nofollow">
                    source
                  </a>
                  )
                </>
              ) : null}
              {r.source.license_type ? ` · ${r.source.license_type}` : ''}
            </p>
          ) : null}
          {r.nutrition_attribution ? <p>Nutrition data: {r.nutrition_attribution}</p> : null}
          <p>
            CookCircle isn&apos;t medical or allergy advice. Always check labels. See our{' '}
            <Link href="/legal/terms#not-medical">terms</Link>.
          </p>
        </footer>
      </article>
    </PublicShell>
  );
}

function Gone() {
  return (
    <PublicShell>
      <h1>This recipe is no longer available</h1>
      <p>
        It was removed from CookCircle. Go to the <Link href="/">home page</Link>.
      </p>
    </PublicShell>
  );
}
