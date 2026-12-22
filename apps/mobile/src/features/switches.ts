/**
 * Feature switches from `GET /v1/config` (D-090). The defaults mirror the server's and are
 * used when config can't be loaded, so optional features fail closed: receipts, barcode and
 * everything community and chat stay hidden unless the server says they're on (D-180, D-200).
 * Pure, unit tested.
 */
export const SWITCH_DEFAULTS = {
  'planning.enabled': true,
  'receipts.import.enabled': false,
  'barcode.lookup.enabled': false,
  'social.enabled': false,
  'social.posting.enabled': false,
  'social.for_you.enabled': false,
  'social.circles.enabled': false,
  'social.gatherings.enabled': false,
  'ugc.recipes.enabled': false,
  'chat.enabled': false,
  /**
   * Not published by the API yet (D-230): chat photos need a configured CSAM provider (D-210),
   * and nothing tells the app whether one is. Absent → off, so photos are never offered.
   */
  'chat.attachments.enabled': false,
} as const;

export type SwitchName = keyof typeof SWITCH_DEFAULTS;

/** Switches that only mean something when a parent switch is also on. */
const REQUIRES: Partial<Record<SwitchName, SwitchName>> = {
  'social.posting.enabled': 'social.enabled',
  'social.for_you.enabled': 'social.enabled',
  'social.circles.enabled': 'social.enabled',
  'social.gatherings.enabled': 'social.enabled',
  'chat.attachments.enabled': 'chat.enabled',
};

export function switchOn(
  switches: Record<string, boolean> | null | undefined,
  name: SwitchName,
): boolean {
  const value = switches?.[name];
  const own = typeof value === 'boolean' ? value : SWITCH_DEFAULTS[name];
  const parent = REQUIRES[name];
  return own && (parent ? switchOn(switches, parent) : true);
}
