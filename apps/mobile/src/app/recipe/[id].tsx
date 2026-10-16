import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, Text, View } from 'react-native';

import { getIngredient } from '@/domain/catalog';
import { recipeCompatibility } from '@/domain/diet';
import { recipeCoverage } from '@/domain/kitchen';
import { RECIPE_BY_ID, RECIPE_SOURCE } from '@/domain/recipes';
import { useFeedback, useMe, useRecipe, useSaved } from '@/data/hooks';
import { useSwitch } from '@/data/cycle2';
import { useIsAccount, useKitchenItems } from '@/features/adapters';
import { lineCoverage } from '@/features/kitchen-model';
import { IngredientList, NutritionPanel, StepList } from '@/features/recipe-parts';
import { isDraft } from '@/features/recs-format';
import { isApiError } from '@/lib/api-error';
import { useAppStore } from '@/store/app-store';
import { formatQty } from '@/ui/format';
import { ErrorState, SkeletonList } from '@/ui/kit';
import { Button, EmptyState, Pill, Screen, SectionTitle, Stepper, Txt } from '@/ui/primitives';
import { CUISINE_FLAG, radius, space, useTheme } from '@/ui/theme';

export default function RecipeScreen() {
  const account = useIsAccount();
  return account ? <AccountRecipe /> : <GuestRecipe />;
}

function Hero({ emoji, title, meta }: { emoji: string; title: string; meta: string }) {
  const theme = useTheme();
  return (
    <>
      <Stack.Screen options={{ title }} />
      <View style={[styles.hero, { backgroundColor: theme.surfaceAlt }]}>
        <Text style={{ fontSize: 72 }} accessible={false}>
          {emoji}
        </Text>
      </View>
      <Txt variant="title" accessibilityRole="header" style={{ marginTop: space.lg }}>
        {title}
      </Txt>
      <Txt tone="muted" style={{ marginTop: space.xs }}>
        {meta}
      </Txt>
    </>
  );
}

function useMeta() {
  const { t } = useTranslation();
  return (cuisine: string, minutes: number, spice: number) =>
    `${CUISINE_FLAG[cuisine as keyof typeof CUISINE_FLAG] ?? ''} ${t(`cuisine.${cuisine}`, { defaultValue: cuisine })} · ⏱ ${t('common.minutes', { count: minutes })} · ${'🌶️'.repeat(spice) || t('spice.0')}`;
}

// ---- Account: server recipe, scaled, with real per-serving nutrition (E03-T07) -------------------

function AccountRecipe() {
  const { t } = useTranslation();
  const meta = useMeta();
  const params = useLocalSearchParams<{ id: string; impression?: string; servings?: string }>();
  const me = useMe();
  const initial = Number(params.servings) || me.data?.household.default_servings || 2;
  const [servings, setServings] = useState(Math.max(1, initial));
  const recipe = useRecipe(params.id, servings);
  const kitchen = useKitchenItems();
  const saved = useSaved();
  const feedback = useFeedback();
  const planning = useSwitch('planning.enabled');
  const [savedOverride, setSavedOverride] = useState<boolean | null>(null);

  if (recipe.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={2} height={200} />
      </Screen>
    );
  }
  if (recipe.isError || !recipe.data) {
    return (
      <Screen edges={[]}>
        {isApiError(recipe.error, 404) || isApiError(recipe.error, 410) ? (
          <EmptyState emoji="🤔" title={t('recipe.notFound')} body={t('recipe.notFoundBody')} />
        ) : (
          <ErrorState onRetry={() => void recipe.refetch()} />
        )}
      </Screen>
    );
  }

  const r = recipe.data;
  const isSaved = savedOverride ?? (saved.data ?? []).some((s) => s.recipe_id === r.id);
  const rows = r.ingredients.map((ing) => {
    const amount = ing.amount === null ? null : Number(ing.amount);
    return {
      key: `${ing.ingredient_id}:${ing.unit}`,
      name: ing.name,
      emoji: ing.emoji ?? '🥫',
      amount: amount === null ? t('recipe.toTaste') : formatQty(amount, ing.unit),
      note: [ing.preparation_note, ing.optional ? t('recipe.optional') : null]
        .filter(Boolean)
        .join(' · '),
      status: lineCoverage(ing.ingredient_id, amount, ing.unit, kitchen.items),
    };
  });

  const toggleSave = () => {
    const next = !isSaved;
    setSavedOverride(next);
    feedback.mutate(
      {
        action: next ? 'save' : 'unsave',
        recipe_id: r.id,
        impression_id: params.impression ?? null,
      },
      { onError: () => setSavedOverride(!next) },
    );
  };

  return (
    <Screen
      edges={[]}
      refreshing={recipe.isRefetching}
      onRefresh={() => void recipe.refetch()}
      footer={
        <View
          style={{
            paddingBottom: space.sm,
            flexDirection: 'row',
            flexWrap: 'wrap',
            gap: space.sm,
          }}>
          <Button
            style={{ flex: 1 }}
            icon="👩‍🍳"
            label={t('recipe.cooked')}
            onPress={() =>
              router.push({
                pathname: '/cook/[id]',
                params: {
                  id: r.id,
                  version: r.version_id,
                  servings: String(servings),
                  ...(params.impression ? { impression: params.impression } : {}),
                },
              })
            }
          />
          <Button
            variant="secondary"
            icon={isSaved ? '★' : '☆'}
            label={isSaved ? t('today.saved') : t('today.save')}
            onPress={toggleSave}
          />
          {planning ? (
            <Button
              variant="secondary"
              icon="🗓️"
              label={t('plan.planThis')}
              accessibilityHint={t('plan.planThisHint')}
              onPress={() =>
                router.push({
                  pathname: '/plan/add',
                  params: { recipeId: r.id, title: r.title, servings: String(servings) },
                })
              }
            />
          ) : null}
        </View>
      }>
      <Hero
        emoji={r.emoji ?? '🍽️'}
        title={r.title}
        meta={meta(r.cuisine, r.time_minutes, r.spice)}
      />
      {isDraft(r.review_state) ? (
        <View style={{ marginTop: space.sm, flexDirection: 'row' }}>
          <Pill tone="neutral" label={r.review_label || t('recipe.draftLabel')} />
        </View>
      ) : null}
      {r.summary ? (
        <Txt style={{ marginTop: space.md }} tone="muted">
          {r.summary}
        </Txt>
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
      <IngredientList rows={rows} />

      <SectionTitle>{`${t('recipe.nutrition')} (${t('recipe.estimate')})`}</SectionTitle>
      <NutritionPanel nutrition={r.nutrition} attribution={r.nutrition_attribution} />

      <SectionTitle>{t('recipe.steps')}</SectionTitle>
      <StepList steps={r.steps} />

      {r.source ? (
        <Txt variant="caption" tone="muted" style={{ marginTop: space.xl }}>
          {t('recipe.source', { source: r.source.attribution ?? r.source.owner })}
        </Txt>
      ) : null}
    </Screen>
  );
}

// ---- Guest: device recipe ----------------------------------------------------------------------

function GuestRecipe() {
  const { t } = useTranslation();
  const meta = useMeta();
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
  const rows = coverage.map((c) => {
    const ing = getIngredient(c.ingredientId);
    return {
      key: c.ingredientId,
      name: ing.name,
      emoji: ing.emoji,
      amount: formatQty(c.needed, c.unit),
      status: c.status,
    };
  });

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
      <Hero
        emoji={recipe.emoji}
        title={recipe.name}
        meta={meta(recipe.cuisine, recipe.minutes, recipe.spice)}
      />
      <View style={{ marginTop: space.sm, flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
        <Pill tone="neutral" label={t('recipe.draftLabel')} />
        {compatibility.notes.includes('halal_meat') ? (
          <Pill tone="primary" label={t('today.halalNote')} />
        ) : null}
      </View>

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
      <IngredientList rows={rows} />

      <SectionTitle>{`${t('recipe.nutrition')} (${t('recipe.estimate')})`}</SectionTitle>
      <NutritionPanel nutrition={null} />

      <SectionTitle>{t('recipe.steps')}</SectionTitle>
      <StepList steps={recipe.steps} />

      <Txt variant="caption" tone="muted" style={{ marginTop: space.xl }}>
        {t('recipe.source', { source: RECIPE_SOURCE })}
      </Txt>
    </Screen>
  );
}

const styles = StyleSheet.create({
  hero: { height: 160, borderRadius: radius.lg, alignItems: 'center', justifyContent: 'center' },
});
