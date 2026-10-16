/**
 * Feature switches from `GET /v1/config` (D-090). The defaults mirror the server's and are
 * used when config can't be loaded, so optional features fail closed: receipts and barcode
 * stay hidden unless the server says they're on (D-180). Pure, unit tested.
 */
export const SWITCH_DEFAULTS = {
  'planning.enabled': true,
  'receipts.import.enabled': false,
  'barcode.lookup.enabled': false,
} as const;

export type SwitchName = keyof typeof SWITCH_DEFAULTS;

export function switchOn(
  switches: Record<string, boolean> | null | undefined,
  name: SwitchName,
): boolean {
  const value = switches?.[name];
  return typeof value === 'boolean' ? value : SWITCH_DEFAULTS[name];
}
