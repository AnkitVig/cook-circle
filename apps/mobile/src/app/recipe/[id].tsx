import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, Text, View } from 'react-native';

import { getIngredient } from '@/domain/catalog';
import { recipeCompatibility } from '@/domain/diet';
import { recipeCoverage, type CoverageStatus } from '@/domain/kitchen';
import { RECIPE_BY_ID, RECIPE_SOURCE } from '@/domain/recipes';
import { useAppStore } from '@/store/app-store';
import { formatQty } from '@/ui/format';
import {
  Button,
  Card,
  EmptyState,
  Pill,
  Screen,
  SectionTitle,
  Stepper,
  Txt,
} from '@/ui/primitives';
import { CUISINE_FLAG, radius, space, useTheme, type Theme } from '@/ui/theme';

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

export default function RecipeScreen() {
  const { t } = useTranslation();
  const theme = useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const recipe = RECIPE_BY_ID.get(id);
  const prefs = useAppStore((s) => s.prefs);
  const pantry = useAppStore((s) => s.pantry);
  const [servings, setServings] = useState(Math.max(1, prefs.householdSize));

  if (!recipe) {
    return (
      <Screen edges={[]}>
        <EmptyState emoji="🤔" title={t('recipe.notFound')} body="" />
      </Screen>
    );
  }

  const coverage = recipeCoverage(recipe, servings, pantry);
  const compatibility = recipeCompatibility(recipe, prefs);

  return (
    <Screen
      edges={[]}
      footer={
        <View style={{ paddingBottom: space.sm }}>
          <Button
            icon="👩‍🍳"
            label={t('recipe.cooked')}
            disabled={!compatibility.compatible}
            onPress={() =>
              router.push({
                pathname: '/cook/[id]',
                params: { id: recipe.id, servings: String(servings) },
              })
            }
          />
        </View>
      }>
      <Stack.Screen options={{ title: recipe.name }} />
      <View style={[styles.hero, { backgroundColor: theme.surfaceAlt }]}>
        <Text style={{ fontSize: 72 }} accessible={false}>
          {recipe.emoji}
        </Text>
      </View>
      <Txt variant="title" accessibilityRole="header" style={{ marginTop: space.lg }}>
        {recipe.name}
      </Txt>
      <Txt tone="muted" style={{ marginTop: space.xs }}>
        {`${CUISINE_FLAG[recipe.cuisine]} ${t(`cuisine.${recipe.cuisine}`)} · ⏱ ${t('common.minutes', { count: recipe.minutes })} · ${'🌶️'.repeat(recipe.spice) || t('spice.0')}`}
      </Txt>
      {compatibility.notes.includes('halal_meat') ? (
        <View style={{ marginTop: space.sm }}>
          <Pill tone="primary" label={t('today.halalNote')} />
        </View>
      ) : null}

      <View style={{ marginTop: space.xl }}>
        <Stepper
          label={t('recipe.servingsLabel')}
          value={servings}
          onChange={setServings}
          min={1}
          max={24}
        />
      </View>

      <SectionTitle>{t('recipe.ingredients')}</SectionTitle>
      <Card style={{ paddingVertical: space.xs }}>
        {coverage.map((c, i) => {
          const ingredient = getIngredient(c.ingredientId);
          const color = statusColor(theme, c.status);
          return (
            <View
              key={c.ingredientId}
              accessible
              accessibilityLabel={`${ingredient.name}, ${formatQty(c.needed, c.unit)}, ${t(`recipe.status_${c.status}`)}`}
              style={[
                styles.ingRow,
                i < coverage.length - 1 && {
                  borderBottomWidth: StyleSheet.hairlineWidth,
                  borderBottomColor: theme.border,
                },
              ]}>
              <View
                style={[
                  styles.statusDot,
                  {
                    borderColor: color,
                    backgroundColor: c.status === 'have' ? color : 'transparent',
                  },
                ]}>
                <Text
                  style={{
                    color: c.status === 'have' ? theme.onPrimary : color,
                    fontSize: 12,
                    fontWeight: '800',
                  }}>
                  {STATUS_ICON[c.status]}
                </Text>
              </View>
              <Text style={{ fontSize: 20 }}>{ingredient.emoji}</Text>
              <View style={{ flex: 1 }}>
                <Txt variant="label">{ingredient.name}</Txt>
                {c.status !== 'have' ? (
                  <Txt variant="caption" style={{ color }}>
                    {t(`recipe.status_${c.status}`)}
                  </Txt>
                ) : null}
              </View>
              <Txt tone="muted" style={{ fontVariant: ['tabular-nums'] }}>
                {formatQty(c.needed, c.unit)}
              </Txt>
            </View>
          );
        })}
      </Card>

      <SectionTitle>{`${t('recipe.nutrition')} (${t('recipe.estimate')})`}</SectionTitle>
      <Card>
        <View style={styles.nutritionRow}>
          {(['calories', 'protein', 'carbs', 'fat'] as const).map((k) => (
            <View
              key={k}
              style={styles.nutrient}
              accessible
              accessibilityLabel={`${t(`recipe.${k}`)}: ${t('common.dash')}`}>
              <Txt variant="title">{t('common.dash')}</Txt>
              <Txt variant="caption" tone="muted">
                {t(`recipe.${k}`)}
              </Txt>
            </View>
          ))}
        </View>
        <Txt variant="caption" tone="muted" style={{ marginTop: space.md }}>
          {t('recipe.nutritionPending')}
        </Txt>
      </Card>

      <SectionTitle>{t('recipe.steps')}</SectionTitle>
      <View style={{ gap: space.lg }}>
        {recipe.steps.map((step, i) => (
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

      <Txt variant="caption" tone="muted" style={{ marginTop: space.xl }}>
        {t('recipe.source', { source: RECIPE_SOURCE })}
      </Txt>
    </Screen>
  );
}

const styles = StyleSheet.create({
  hero: { height: 160, borderRadius: radius.lg, alignItems: 'center', justifyContent: 'center' },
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
  step: { flexDirection: 'row', gap: space.md },
  stepNum: {
    width: 32,
    height: 32,
    borderRadius: 16,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
