import { ImageResponse } from 'next/og';

import { completeNutrition, formatMinutes, getPublicRecipe } from '@/lib/public-recipe';

export const alt = 'CookCircle recipe';
export const size = { width: 1200, height: 630 };
export const contentType = 'image/png';

/**
 * Social preview: title, emoji, time, and kcal/protein only when nutrition is complete.
 * Emoji are drawn with the default Twemoji set, which next/og fetches from a CDN at render
 * time; the recipe text itself never leaves this server.
 */
export default async function Image({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const result = await getPublicRecipe(slug);
  const r = result.ok ? result.data : null;
  const nutrition = r ? completeNutrition(r) : null;
  const kcal = nutrition?.nutrients.energy_kcal?.display;
  const protein = nutrition?.nutrients.protein_g?.display;

  return new ImageResponse(
    <div
      style={{
        width: '100%',
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        background: '#FFF8F0',
        color: '#2A1C12',
        padding: 72,
        fontFamily: 'sans-serif',
      }}>
      <div
        style={{ display: 'flex', alignItems: 'center', gap: 20, fontSize: 36, fontWeight: 700 }}>
        <div style={{ width: 48, height: 48, borderRadius: 24, background: '#D9631E' }} />
        CookCircle
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
        {r?.emoji ? <div style={{ fontSize: 120 }}>{r.emoji}</div> : null}
        <div style={{ fontSize: 72, fontWeight: 700, lineHeight: 1.1 }}>
          {r ? r.title.slice(0, 80) : 'A recipe on CookCircle'}
        </div>
      </div>
      <div style={{ display: 'flex', gap: 48, fontSize: 36, color: '#76604F' }}>
        {r ? <div style={{ display: 'flex' }}>{formatMinutes(r.time_minutes)}</div> : null}
        {r ? <div style={{ display: 'flex' }}>{`Serves ${r.yield_servings}`}</div> : null}
        {kcal ? <div style={{ display: 'flex' }}>{`≈ ${kcal} kcal`}</div> : null}
        {protein ? <div style={{ display: 'flex' }}>{`${protein} g protein`}</div> : null}
      </div>
    </div>,
    size,
  );
}
