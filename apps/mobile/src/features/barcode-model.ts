/**
 * Barcode product → diary values (Part 1d). Open Food Facts gives values per 100 g or
 * 100 ml; the person confirms the amount. Unknown stays null (never 0). Pure, unit tested.
 */
export const BARCODE_CORE = ['energy_kcal', 'protein_g', 'carb_g', 'fat_g'] as const;

type Nutrients = Record<string, string | number | null | undefined>;

function scaled(value: string | number | null | undefined, amount: number): string | null {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  if (!Number.isFinite(n)) return null;
  // Two decimals are plenty for a manual entry; the server keeps Decimal precision.
  return String(Math.round(((n * amount) / 100) * 100) / 100);
}

export function barcodeEntry(
  food: { product_name: string | null; brand: string | null; nutrients_per_100g: Nutrients },
  amount: number,
  unit: 'g' | 'ml',
  fallbackLabel: string,
) {
  const n = food.nutrients_per_100g;
  const name = [food.brand, food.product_name].filter(Boolean).join(' ') || fallbackLabel;
  return {
    kind: 'manual' as const,
    label: `${name} (${amount} ${unit})`.slice(0, 200),
    kcal: scaled(n.energy_kcal, amount),
    protein_g: scaled(n.protein_g, amount),
    carb_g: scaled(n.carb_g, amount),
    fat_g: scaled(n.fat_g, amount),
  };
}

/** Accepts the digits a person types; the server validates the check digit. */
export function cleanGtin(text: string): string | null {
  const digits = text.replace(/\D/g, '');
  return [8, 12, 13, 14].includes(digits.length) ? digits : null;
}
