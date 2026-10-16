import type { ReservationLine } from 'api-client';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';

import { formatQty } from '@/ui/format';
import { Card, Pill, Txt } from '@/ui/primitives';
import { space, useTheme } from '@/ui/theme';

const TONE = {
  reserved: 'success',
  short: 'caution',
  not_in_pantry: 'neutral',
  check_pantry: 'caution',
} as const;

const amount = (v: string | null, unit: string | null) =>
  v === null ? null : formatQty(Number(v), unit ?? '');

/** What a planned meal holds in the kitchen, line by line. Holds are not stock changes. */
export function ReservationList({ lines }: { lines: ReservationLine[] }) {
  const { t } = useTranslation();
  const theme = useTheme();
  if (lines.length === 0) return null;
  return (
    <Card style={{ paddingVertical: space.xs }}>
      {lines.map((l, i) => {
        const needed = amount(l.needed, l.unit);
        const held = amount(l.reserved, l.unit);
        const detail =
          l.outcome === 'reserved' || l.outcome === 'short'
            ? t('plan.heldOf', {
                held: held ?? t('common.dash'),
                needed: needed ?? t('common.dash'),
              })
            : (needed ?? t('recipe.toTaste'));
        return (
          <View
            key={`${l.ingredient_id}:${i}`}
            accessible
            accessibilityLabel={`${l.ingredient_name ?? ''}, ${detail}, ${t(`plan.outcome_${l.outcome}`)}`}
            style={[
              styles.row,
              i < lines.length - 1 && {
                borderBottomWidth: StyleSheet.hairlineWidth,
                borderBottomColor: theme.border,
              },
            ]}>
            <View style={{ flex: 1, gap: 2 }}>
              <Txt variant="label">{l.ingredient_name ?? ''}</Txt>
              <Txt variant="caption" tone="muted">
                {detail}
              </Txt>
            </View>
            <Pill tone={TONE[l.outcome]} label={t(`plan.outcome_${l.outcome}`)} />
          </View>
        );
      })}
    </Card>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    minHeight: 52,
    paddingVertical: space.sm,
  },
});
