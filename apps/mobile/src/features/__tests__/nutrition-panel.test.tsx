import '@/i18n';

import { describe, expect, it } from '@jest/globals';
import { fireEvent, render, screen } from '@testing-library/react-native';
import type { Nutrition } from 'api-client';

import { NutritionPanel } from '../recipe-parts';

describe('NutritionPanel', () => {
  it('renders partial nutrition with dashes for unknown values, never 0', async () => {
    // Shape seen with real CNF data: paneer has no CNF match, so macros are null.
    const nutrition: Nutrition = {
      basis: 'per_serving',
      status: 'partial',
      nutrients: {
        energy_kcal: { value: '312.40', display: '310' },
        protein_g: null,
        carb_g: null,
        fat_g: null,
      },
      missing: ['protein_g', 'carb_g', 'fat_g'],
      assumptions: ['Paneer: no reviewed CNF match yet'],
      sources: [{ provider: 'CNF', version: '2015' }],
    };
    await render(<NutritionPanel nutrition={nutrition} attribution="Health Canada CNF" />);
    expect(screen.getByText('310')).toBeTruthy();
    expect(screen.getAllByText('—')).toHaveLength(3);
    expect(screen.queryByText('0')).toBeNull();
    expect(screen.queryByText('0 g')).toBeNull();
    expect(screen.getByLabelText('Protein: unknown')).toBeTruthy();

    await fireEvent.press(screen.getByRole('button', { name: 'How we calculated this' }));
    expect(screen.getByText('• Paneer: no reviewed CNF match yet')).toBeTruthy();
    expect(screen.getByText('Protein, Carbs, Fat')).toBeTruthy();
    expect(screen.getByText('• CNF 2015')).toBeTruthy();
  });

  it('shows all dashes and a pending note when nutrition was never computed', async () => {
    await render(<NutritionPanel nutrition={null} />);
    expect(screen.getAllByText('—')).toHaveLength(4);
    expect(screen.queryByRole('button', { name: 'How we calculated this' })).toBeNull();
  });
});
