import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, Text, View } from 'react-native';

import { recommend, type Recommendation, type RecommendMode } from '@/domain/recommend';
import type { Cuisine } from '@/domain/types';
import { activeSkipped, useAppStore } from '@/store/app-store';
import { nameList } from '@/ui/format';
import {
  Button,
  Card,
  Chip,
  ChipRow,
  EmptyState,
  Pill,
  Screen,
  Segmented,
  Txt,
} from '@/ui/primitives';
import { CUISINE_FLAG, radius, space, useTheme } from '@/ui/theme';

const CUISINES: Cuisine[] = ['indian', 'american', 'canadian'];

function greetingKey(hour: number) {
  if (hour < 12) return 'today.morning';
  if (hour < 17) return 'today.afternoon';
  return 'today.evening';
}

export default function TodayScreen() {
  const { t } = useTranslation();
  const prefs = useAppStore((s) => s.prefs);
  const targets = useAppStore((s) => s.targets);
  const pantry = useAppStore((s) => s.pantry);
  const mode = useAppStore((s) => s.recMode);
  const setMode = useAppStore((s) => s.setRecMode);
  const skippedState = useAppStore((s) => s.skipped);
  const skipRecipe = useAppStore((s) => s.skipRecipe);
  const clearSkipped = useAppStore((s) => s.clearSkipped);
  const [cuisine, setCuisine] = useState<Cuisine | null>(null);

  const skipped = activeSkipped(skippedState);
  const recs = useMemo(
    () => recommend({ prefs, pantry, mode, skipped, cuisine }),
    [prefs, pantry, mode, skipped, cuisine],
  );

  return (
    <Screen>
      <Txt variant="caption" tone="muted">
        {new Date().toLocaleDateString(undefined, {
          weekday: 'long',
          month: 'long',
          day: 'numeric',
        })}
      </Txt>
      <Txt variant="display" accessibilityRole="header">
        {t(greetingKey(new Date().getHours()))}
      </Txt>
      <Txt tone="muted" style={{ marginBottom: space.lg }}>
        {t('today.subtitle')}
      </Txt>

      {targets.mode === 'custom' ? (
        <Card style={styles.targets}>
          <Text style={{ fontSize: 20 }}>🎯</Text>
          <Txt variant="caption" style={{ flex: 1 }}>
            {t('today.targetsCustom', {
              kcal: targets.kcal,
              protein: targets.proteinG,
              carbs: targets.carbsG,
              fat: targets.fatG,
            })}
          </Txt>
        </Card>
      ) : targets.mode === 'more_protein' ? (
        <Card style={styles.targets}>
          <Text style={{ fontSize: 20 }}>💪</Text>
          <Txt variant="caption">{t('today.targetsProtein')}</Txt>
        </Card>
      ) : null}

      <Segmented<RecommendMode>
        value={mode}
        onChange={setMode}
        options={[
          { value: 'use_what_we_have', label: t('today.modeHave') },
          { value: 'allow_missing', label: t('today.modeMissing') },
        ]}
      />
      <View style={{ marginTop: space.md, marginBottom: space.lg }}>
        <ChipRow>
          <Chip
            mode="radio"
            label={t('cuisine.all')}
            selected={cuisine === null}
            onPress={() => setCuisine(null)}
          />
          {CUISINES.map((c) => (
            <Chip
              key={c}
              mode="radio"
              emoji={CUISINE_FLAG[c]}
              label={t(`cuisine.${c}`)}
              selected={cuisine === c}
              onPress={() => setCuisine(c)}
            />
          ))}
        </ChipRow>
      </View>

      {recs.length === 0 ? (
        <EmptyState
          emoji="🧺"
          title={t('today.emptyTitle')}
          body={mode === 'use_what_we_have' ? t('today.emptyHave') : t('today.emptyMissing')}>
          <Button
            label={t('today.addGroceries')}
            icon="➕"
            onPress={() => router.push('/pantry/add')}
          />
          {mode === 'use_what_we_have' ? (
            <Button
              variant="secondary"
              label={t('today.allowMissing')}
              onPress={() => setMode('allow_missing')}
            />
          ) : null}
        </EmptyState>
      ) : (
        <View style={{ gap: space.md }}>
          {recs.map((r) => (
            <RecommendationCard key={r.recipe.id} rec={r} onSkip={() => skipRecipe(r.recipe.id)} />
          ))}
        </View>
      )}

      {skipped.length > 0 ? (
        <View style={styles.skipped}>
          <Txt variant="caption" tone="muted">
            {t('today.skippedCount', { count: skipped.length })}
          </Txt>
          <Button variant="ghost" label={t('today.showSkipped')} onPress={clearSkipped} />
        </View>
      ) : null}
    </Screen>
  );
}

function RecommendationCard({ rec, onSkip }: { rec: Recommendation; onSkip: () => void }) {
  const theme = useTheme();
  const { t } = useTranslation();
  const { recipe, coverage, missing, checkAmount, uses } = rec;
  const have = coverage.length - missing.length;
  const ratio = have / coverage.length;
  // Green only when every amount is known to be enough; presence alone is not enough stock.
  const confirmed = ratio === 1 && checkAmount.length === 0;
  const coverageText = confirmed
    ? t('today.coverageConfirmed', { total: coverage.length })
    : t('today.coverage', { have, total: coverage.length });

  return (
    <Card style={{ gap: space.md }}>
      <View style={styles.cardHead}>
        <View style={[styles.emojiBox, { backgroundColor: theme.surfaceAlt }]}>
          <Text style={{ fontSize: 34 }} accessible={false}>
            {recipe.emoji}
          </Text>
        </View>
        <View style={{ flex: 1, gap: 2 }}>
          <Txt variant="heading">{recipe.name}</Txt>
          <Txt variant="caption" tone="muted">
            {`${CUISINE_FLAG[recipe.cuisine]} ${t(`cuisine.${recipe.cuisine}`)} · ${t('common.minutes', { count: recipe.minutes })} · ${t('common.servings', { count: rec.servings })}`}
          </Txt>
        </View>
      </View>

      <View accessible accessibilityLabel={coverageText} style={{ gap: 6 }}>
        <View style={[styles.track, { backgroundColor: theme.neutralSoft }]}>
          <View
            style={[
              styles.fill,
              {
                width: `${Math.round(ratio * 100)}%`,
                backgroundColor: confirmed ? theme.success : theme.primary,
              },
            ]}
          />
        </View>
        <Txt variant="caption" tone={confirmed ? 'success' : 'muted'}>
          {coverageText}
        </Txt>
      </View>

      <View style={{ gap: 6 }}>
        {uses.length > 0 ? (
          <Txt variant="caption">{`✨ ${t('today.uses', { list: nameList(uses) })}`}</Txt>
        ) : null}
        {rec.cuisineMatch && uses.length === 0 ? (
          <Txt variant="caption">{`✨ ${t('today.matchesCuisine', { cuisine: t(`cuisine.${recipe.cuisine}`) })}`}</Txt>
        ) : null}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
          {missing.length > 0 ? (
            <Pill
              tone="neutral"
              label={t('today.need', { list: nameList(missing.map((m) => m.ingredientId)) })}
            />
          ) : null}
          {checkAmount.length > 0 ? (
            <Pill
              tone="caution"
              label={t('today.checkAmount', {
                list: nameList(
                  checkAmount.map((m) => m.ingredientId),
                  2,
                ),
              })}
            />
          ) : null}
          {rec.compatibility.notes.includes('halal_meat') ? (
            <Pill tone="primary" label={t('today.halalNote')} />
          ) : null}
          {rec.compatibility.notes.includes('check_labels') ? (
            <Pill tone="caution" label={t('today.labelsNote')} />
          ) : null}
        </View>
      </View>

      <View style={{ flexDirection: 'row', gap: space.sm }}>
        <Button
          style={{ flex: 1 }}
          label={t('today.cookThis')}
          onPress={() => router.push({ pathname: '/recipe/[id]', params: { id: recipe.id } })}
        />
        <Button variant="secondary" label={t('today.skip')} onPress={onSkip} />
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  targets: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    padding: space.md,
    marginBottom: space.lg,
  },
  cardHead: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  emojiBox: {
    width: 64,
    height: 64,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  track: { height: 8, borderRadius: 4, overflow: 'hidden' },
  fill: { height: 8, borderRadius: 4 },
  skipped: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginTop: space.lg,
  },
});
