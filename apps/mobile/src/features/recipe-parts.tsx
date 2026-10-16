import type { Nutrition } from 'api-client';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { CoverageStatus } from '@/domain/kitchen';
import { CORE_NUTRIENTS, DASH, snapshotNutrient } from '@/lib/nutrition-format';
import { Card, Txt } from '@/ui/primitives';
import { space, useTheme, type Theme } from '@/ui/theme';

const STATUS_ICON: Record<CoverageStatus, string> = {
  have: '✓',
  short: '!',
  check_amount: '?',
  missing: '+',
};

function statusColor(theme: Theme, s: CoverageStatus) {
  return {
    have: theme.success,
    short: theme.caution,
    check_amount: theme.caution,
    missing: theme.textMuted,
  }[s];
}

export type IngredientRowModel = {
  key: string;
  name: string;
  emoji: string;
  amount: string;
  status: CoverageStatus;
  note?: string | null;
};

export function IngredientList({ rows }: { rows: IngredientRowModel[] }) {
  const theme = useTheme();
  const { t } = useTranslation();
  return (
    <Card style={{ paddingVertical: space.xs }}>
      {rows.map((r, i) => {
        const color = statusColor(theme, r.status);
        return (
          <View
            key={r.key}
            accessible
            accessibilityLabel={[r.name, r.amount, t(`recipe.status_${r.status}`), r.note]
              .filter(Boolean)
              .join(', ')}
            style={[
              styles.ingRow,
              i < rows.length - 1 && {
                borderBottomWidth: StyleSheet.hairlineWidth,
                borderBottomColor: theme.border,
              },
            ]}>
            <View
              style={[
                styles.statusDot,
                {
                  borderColor: color,
                  backgroundColor: r.status === 'have' ? color : 'transparent',
                },
              ]}>
              <Text
                style={{
                  color: r.status === 'have' ? theme.onPrimary : color,
                  fontSize: 12,
                  fontWeight: '800',
                }}>
                {STATUS_ICON[r.status]}
              </Text>
            </View>
            <Text style={{ fontSize: 20 }}>{r.emoji}</Text>
            <View style={{ flex: 1 }}>
              <Txt variant="label">{r.name}</Txt>
              {r.note ? (
                <Txt variant="caption" tone="muted">
                  {r.note}
                </Txt>
              ) : null}
              {r.status !== 'have' ? (
                <Txt variant="caption" style={{ color }}>
                  {t(`recipe.status_${r.status}`)}
                </Txt>
              ) : null}
            </View>
            <Txt tone="muted" style={{ fontVariant: ['tabular-nums'] }}>
              {r.amount}
            </Txt>
          </View>
        );
      })}
    </Card>
  );
}

const LABEL: Record<string, string> = {
  energy_kcal: 'recipe.calories',
  protein_g: 'recipe.protein',
  carb_g: 'recipe.carbs',
  fat_g: 'recipe.fat',
};

/**
 * Per-serving nutrition, labelled "est." Unknown values show "—" (constitution III), and a
 * "How we calculated this" section lists assumptions, sources and what's missing (Part 1d).
 */
export function NutritionPanel({
  nutrition,
  attribution,
}: {
  nutrition: Nutrition | null;
  attribution?: string | null;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const [open, setOpen] = useState(false);
  const status = nutrition?.status ?? 'unknown';

  return (
    <Card>
      <View style={styles.nutritionRow}>
        {CORE_NUTRIENTS.map((code) => {
          const value = snapshotNutrient(nutrition, code);
          const unit = code === 'energy_kcal' ? '' : ' g';
          const shown = value === DASH ? DASH : `${value}${unit}`;
          return (
            <View
              key={code}
              style={styles.nutrient}
              accessible
              accessibilityLabel={`${t(LABEL[code])}: ${value === DASH ? t('recipe.unknown') : shown}`}>
              <Txt variant="title">{shown}</Txt>
              <Txt variant="caption" tone="muted">
                {t(LABEL[code])}
              </Txt>
            </View>
          );
        })}
      </View>
      {status === 'unknown' ? (
        <Txt variant="caption" tone="muted" style={{ marginTop: space.md }}>
          {t('recipe.nutritionPending')}
        </Txt>
      ) : status === 'partial' ? (
        <Txt variant="caption" tone="muted" style={{ marginTop: space.md }}>
          {t('recipe.nutritionPartial')}
        </Txt>
      ) : null}

      {nutrition ? (
        <>
          <Pressable
            accessibilityRole="button"
            accessibilityState={{ expanded: open }}
            accessibilityLabel={t('recipe.howCalculated')}
            onPress={() => setOpen((o) => !o)}
            style={styles.howToggle}>
            <Txt variant="label" tone="primary">
              {`${open ? '▾' : '▸'} ${t('recipe.howCalculated')}`}
            </Txt>
          </Pressable>
          {open ? (
            <View style={{ gap: space.sm }}>
              <Txt variant="caption" tone="muted">
                {t('recipe.howBody')}
              </Txt>
              {nutrition.missing.length > 0 ? (
                <View>
                  <Txt variant="label">{t('recipe.missingTitle')}</Txt>
                  <Txt variant="caption" tone="muted">
                    {nutrition.missing
                      .map((m) => t(`nutrient.${m}`, { defaultValue: m }))
                      .join(', ')}
                  </Txt>
                </View>
              ) : null}
              {nutrition.assumptions.length > 0 ? (
                <View>
                  <Txt variant="label">{t('recipe.assumptionsTitle')}</Txt>
                  {nutrition.assumptions.map((a, i) => (
                    <Txt key={i} variant="caption" tone="muted">
                      {`• ${a}`}
                    </Txt>
                  ))}
                </View>
              ) : null}
              {nutrition.sources.length > 0 ? (
                <View>
                  <Txt variant="label">{t('recipe.sourcesTitle')}</Txt>
                  {nutrition.sources.map((s, i) => (
                    <Txt key={i} variant="caption" tone="muted">
                      {`• ${s.provider} ${s.version}`}
                    </Txt>
                  ))}
                </View>
              ) : null}
              {attribution ? (
                <Txt variant="caption" style={{ color: theme.textMuted }}>
                  {attribution}
                </Txt>
              ) : null}
            </View>
          ) : null}
        </>
      ) : null}
    </Card>
  );
}

export function StepList({ steps }: { steps: string[] }) {
  const theme = useTheme();
  return (
    <View style={{ gap: space.lg }}>
      {steps.map((step, i) => (
        <View key={i} style={styles.step}>
          <View style={[styles.stepNum, { backgroundColor: theme.primarySoft }]}>
            <Txt variant="label" tone="primary">
              {String(i + 1)}
            </Txt>
          </View>
          <Txt style={{ flex: 1, fontSize: 18, lineHeight: 27 }}>{step}</Txt>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  ingRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    minHeight: 52,
    paddingVertical: space.sm,
  },
  statusDot: {
    width: 22,
    height: 22,
    borderRadius: 11,
    borderWidth: 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  nutritionRow: { flexDirection: 'row', justifyContent: 'space-between' },
  nutrient: { alignItems: 'center', flex: 1 },
  howToggle: { minHeight: 44, justifyContent: 'center', marginTop: space.sm },
  step: { flexDirection: 'row', gap: space.md },
  stepNum: {
    width: 32,
    height: 32,
    borderRadius: 16,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
