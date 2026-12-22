import type { Card as ApiCard, FeedbackIn, RecommendationRequest } from 'api-client';
import { router } from 'expo-router';
import { useCallback, useMemo, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { FlatList, StyleSheet, Text, View } from 'react-native';

import { recommend, type RecommendMode } from '@/domain/recommend';
import { RECIPES } from '@/domain/recipes';
import type { Cuisine } from '@/domain/types';
import {
  useFeedback,
  useRecommendations,
  useRefetchOnFocusIfStale,
  useUndoFeedback,
} from '@/data/hooks';
import { useCommunityAvailable } from '@/data/community';
import { useSwitch } from '@/data/cycle2';
import { useIsAccount, useProfileSource } from '@/features/adapters';
import { cardFromApi, cardFromGuest } from '@/features/card-model';
import { MiniCard, RecipeCard, type CardModel } from '@/features/recipe-card';
import { mealPick } from '@/features/today-meal-pick';
import { rowTitle } from '@/features/recs-format';
import { isApiError } from '@/lib/api-error';
import { activeSkipped, useAppStore } from '@/store/app-store';
import { Banner, ErrorState, Sheet, SkeletonList, Snackbar, type SnackbarState } from '@/ui/kit';
import {
  Button,
  Card,
  Chip,
  ChipRow,
  EmptyState,
  OptionCard,
  Pill,
  Screen,
  SectionTitle,
  Segmented,
  Txt,
} from '@/ui/primitives';
import { CUISINE_FLAG, space, useTheme } from '@/ui/theme';

const CUISINES: Cuisine[] = ['indian', 'american', 'canadian'];
const TIMES = [15, 30, 45, null] as const;
const HIDE_REASONS = [
  'not_interested',
  'dont_like_ingredient',
  'too_long',
  'too_spicy',
  'other',
] as const;

function greetingKey(hour: number) {
  if (hour < 12) return 'today.morning';
  if (hour < 17) return 'today.afternoon';
  return 'today.evening';
}

export default function TodayScreen() {
  const { t } = useTranslation();
  const account = useIsAccount();
  const community = useCommunityAvailable();
  const [showFilters, setShowFilters] = useState(false);
  const { targets } = useProfileSource();
  const mode = useAppStore((s) => s.recMode);
  const setMode = useAppStore((s) => s.setRecMode);
  const [cuisine, setCuisine] = useState<Cuisine | null>(null);
  const [time, setTime] = useState<number | null>(null);
  const [snack, setSnack] = useState<SnackbarState>(null);
  const dismissSnack = useCallback(() => setSnack(null), []);

  const filters = { mode, cuisine, time };

  const header = (
    <>
      <Txt variant="caption" tone="muted">
        {new Date().toLocaleDateString(undefined, {
          weekday: 'long',
          month: 'long',
          day: 'numeric',
        })}
      </Txt>
      <Txt variant="display" accessibilityRole="header">
        {t('today.decisionTitle')}
      </Txt>
      <Txt tone="muted" style={{ marginBottom: space.lg }}>
        {t(greetingKey(new Date().getHours()))} · {t('today.subtitle')}
      </Txt>

      {targets.mode === 'custom' && targets.kcal !== null ? (
        <Card style={styles.targets}>
          <Text style={{ fontSize: 20 }} accessible={false}>
            🎯
          </Text>
          <Txt variant="caption" style={{ flex: 1 }}>
            {t('today.targetsCustom', {
              kcal: targets.kcal,
              protein: targets.proteinG ?? t('common.dash'),
              carbs: targets.carbsG ?? t('common.dash'),
              fat: targets.fatG ?? t('common.dash'),
            })}
          </Txt>
        </Card>
      ) : targets.mode === 'more_protein' ? (
        <Card style={styles.targets}>
          <Text style={{ fontSize: 20 }} accessible={false}>
            💪
          </Text>
          <Txt variant="caption">{t('today.targetsProtein')}</Txt>
        </Card>
      ) : null}
    </>
  );

  const controls = (
    <View style={styles.controls}>
      <Button
        label={t(showFilters ? 'today.hideFilters' : 'today.showFilters')}
        variant="secondary"
        onPress={() => setShowFilters((value) => !value)}
      />
      {showFilters ? (
        <>
          <Segmented<RecommendMode>
            value={mode}
            onChange={setMode}
            options={[
              { value: 'use_what_we_have', label: t('today.modeHave') },
              { value: 'allow_missing', label: t('today.modeMissing') },
            ]}
          />
          <View style={{ marginTop: space.md, gap: space.sm }}>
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
            <ChipRow>
              {TIMES.map((m) => (
                <Chip
                  key={String(m)}
                  mode="radio"
                  emoji="⏱"
                  label={m === null ? t('today.timeAny') : t('common.minutes', { count: m })}
                  selected={time === m}
                  onPress={() => setTime(m)}
                />
              ))}
            </ChipRow>
          </View>
        </>
      ) : null}
      <View style={styles.quickLinks}>
        <Button
          label={t('today.openDiary')}
          variant="ghost"
          onPress={() => router.push('/(tabs)/diary')}
        />
        {community ? (
          <Button
            label={t('today.openCommunity')}
            variant="ghost"
            onPress={() => router.push('/(tabs)/community')}
          />
        ) : account ? (
          <Txt variant="caption" tone="muted">
            {t('today.communityPilot')}
          </Txt>
        ) : null}
      </View>
    </View>
  );

  return (
    <View style={{ flex: 1 }}>
      {account ? (
        <AccountToday filters={filters} setSnack={setSnack} header={header} controls={controls} />
      ) : (
        <GuestToday filters={filters} header={header} controls={controls} />
      )}
      <Snackbar state={snack} onDismiss={dismissSnack} />
    </View>
  );
}

type Filters = { mode: RecommendMode; cuisine: Cuisine | null; time: number | null };

function Empty({ mode, setMode }: { mode: RecommendMode; setMode: (m: RecommendMode) => void }) {
  const { t } = useTranslation();
  return (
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
  );
}

// ---- Guest: device-only recommendations (D-093) ------------------------------------------------

function GuestToday({
  filters,
  header,
  controls,
}: {
  filters: Filters;
  header: ReactNode;
  controls: ReactNode;
}) {
  const { t } = useTranslation();
  const prefs = useAppStore((s) => s.prefs);
  const pantry = useAppStore((s) => s.pantry);
  const setMode = useAppStore((s) => s.setRecMode);
  const skippedState = useAppStore((s) => s.skipped);
  const skipRecipe = useAppStore((s) => s.skipRecipe);
  const clearSkipped = useAppStore((s) => s.clearSkipped);
  const skipped = activeSkipped(skippedState);
  const [selection, setSelection] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);

  const cards = useMemo(() => {
    const recipes =
      filters.time === null ? RECIPES : RECIPES.filter((r) => r.minutes <= (filters.time ?? 0));
    return recommend({
      prefs,
      pantry,
      mode: filters.mode,
      skipped,
      cuisine: filters.cuisine,
      recipes,
    }).map((r) => cardFromGuest(r, t));
  }, [prefs, pantry, filters.mode, filters.cuisine, filters.time, skipped, t]);

  const pick = mealPick(cards, (card) => card.recipeId, selection);
  const open = (card: CardModel) =>
    router.push({ pathname: '/recipe/[id]', params: { id: card.recipeId } });
  return (
    <Screen>
      {header}
      {pick.current ? (
        <View style={{ gap: space.md }}>
          <MealSpotlight next={pick.next && (() => setSelection(pick.next?.recipeId ?? null))}>
            <RecipeCard
              key={pick.current.key}
              card={pick.current}
              onCook={() => pick.current && open(pick.current)}
              onSkip={() => pick.current && skipRecipe(pick.current.recipeId)}
            />
          </MealSpotlight>
          {pick.others.length > 0 ? (
            <Button
              label={t(expanded ? 'today.hideOptions' : 'today.moreOptions')}
              variant="ghost"
              onPress={() => setExpanded((value) => !value)}
            />
          ) : null}
          {expanded
            ? pick.others.map((card) => (
                <RecipeCard
                  key={card.key}
                  card={card}
                  onCook={() => open(card)}
                  onSkip={() => skipRecipe(card.recipeId)}
                />
              ))
            : null}
        </View>
      ) : (
        <Empty mode={filters.mode} setMode={setMode} />
      )}
      {controls}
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

// ---- Account: server recommendations with feedback (E05) ----------------------------------------

function AccountToday({
  filters,
  header,
  controls,
  setSnack,
}: {
  filters: Filters;
  header: ReactNode;
  controls: ReactNode;
  setSnack: (s: SnackbarState) => void;
}) {
  const { t, i18n } = useTranslation();
  const setMode = useAppStore((s) => s.setRecMode);
  const params: RecommendationRequest = {
    mode: filters.mode,
    cuisine: filters.cuisine,
    time_available: filters.time,
  };
  const recs = useRecommendations(params);
  useRefetchOnFocusIfStale(recs);
  const feedback = useFeedback();
  const planning = useSwitch('planning.enabled');
  const undo = useUndoFeedback();
  // Skip/hide take effect immediately on screen; saved state is overridden until refetch.
  const [removed, setRemoved] = useState<Set<string>>(() => new Set());
  const [savedOverride, setSavedOverride] = useState<Record<string, boolean>>({});
  const [selection, setSelection] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [hideFor, setHideFor] = useState<ApiCard | null>(null);

  const exists = useCallback((key: string) => i18n.exists(key), [i18n]);
  const model = useCallback(
    (c: ApiCard): CardModel => {
      const m = cardFromApi(c, t, exists);
      return { ...m, saved: savedOverride[c.recipe_id] ?? c.saved };
    },
    [t, exists, savedOverride],
  );

  const all = recs.data;
  const today = (all?.today ?? []).filter((c) => !removed.has(c.recipe_id));
  const rows = (all?.rows ?? [])
    .map((r) => ({ ...r, items: r.items.filter((c) => !removed.has(c.recipe_id)) }))
    .filter((r) => r.items.length > 0);

  const send = async (
    card: ApiCard,
    action: FeedbackIn['action'],
    reason?: FeedbackIn['reason'],
  ) => {
    const body: FeedbackIn = {
      action,
      recipe_id: card.recipe_id,
      impression_id: card.impression_id,
      reason: reason ?? null,
    };
    return feedback.mutateAsync(body);
  };

  const removeWithUndo = async (
    card: ApiCard,
    action: 'skip' | 'hide',
    reason?: FeedbackIn['reason'],
  ) => {
    setRemoved((s) => new Set(s).add(card.recipe_id));
    try {
      const out = await send(card, action, reason);
      setSnack({
        message: t(action === 'skip' ? 'today.skippedToast' : 'today.hiddenToast', {
          title: card.title,
        }),
        actionLabel: t('common.undo'),
        onAction: () => {
          setRemoved((s) => {
            const next = new Set(s);
            next.delete(card.recipe_id);
            return next;
          });
          undo.mutate({ id: out.id });
        },
      });
    } catch {
      setRemoved((s) => {
        const next = new Set(s);
        next.delete(card.recipe_id);
        return next;
      });
      setSnack({ message: t('errors.actionFailed') });
    }
  };

  const toggleSave = async (card: ApiCard) => {
    const wasSaved = savedOverride[card.recipe_id] ?? card.saved;
    setSavedOverride((s) => ({ ...s, [card.recipe_id]: !wasSaved }));
    try {
      const out = await send(card, wasSaved ? 'unsave' : 'save');
      setSnack({
        message: t(wasSaved ? 'today.unsavedToast' : 'today.savedToast', { title: card.title }),
        actionLabel: t('common.undo'),
        onAction: () => {
          setSavedOverride((s) => ({ ...s, [card.recipe_id]: wasSaved }));
          // Undo of a save removes it server-side; undoing an unsave re-saves explicitly.
          if (wasSaved)
            feedback.mutate({
              action: 'save',
              recipe_id: card.recipe_id,
              impression_id: card.impression_id,
            });
          else undo.mutate({ id: out.id });
        },
      });
    } catch {
      setSavedOverride((s) => ({ ...s, [card.recipe_id]: wasSaved }));
      setSnack({ message: t('errors.actionFailed') });
    }
  };

  const open = (card: ApiCard) => {
    feedback.mutate({
      action: 'open',
      recipe_id: card.recipe_id,
      impression_id: card.impression_id,
    });
    router.push({
      pathname: '/recipe/[id]',
      params: { id: card.slug, impression: card.impression_id, servings: String(card.servings) },
    });
  };

  const candidates = today.length
    ? today
    : [...new Map(rows.flatMap((row) => row.items).map((item) => [item.recipe_id, item])).values()];
  const pick = mealPick(candidates, (card) => card.recipe_id, selection);
  const renderMeal = (c: ApiCard) => (
    <RecipeCard
      key={c.impression_id}
      card={model(c)}
      onCook={() => open(c)}
      onSkip={() => void removeWithUndo(c, 'skip')}
      onSave={() => void toggleSave(c)}
      onHide={() => setHideFor(c)}
      onPlan={
        planning
          ? () =>
              router.push({
                pathname: '/plan/add',
                params: { recipeId: c.recipe_id, title: c.title, servings: String(c.servings) },
              })
          : undefined
      }
    />
  );
  const rateLimited = isApiError(recs.error, 429);

  return (
    <Screen refreshing={recs.isRefetching} onRefresh={() => void recs.refetch()}>
      {header}

      {all?.personalized ? (
        <View style={{ marginBottom: space.md, flexDirection: 'row' }}>
          <Pill tone="primary" label={t('today.personalized')} />
        </View>
      ) : null}
      {rateLimited && all ? (
        <View style={{ marginBottom: space.md }}>
          <Banner tone="caution" icon="⏳">
            {t('today.rateLimited')}
          </Banner>
        </View>
      ) : null}

      {recs.isPending ? (
        <SkeletonList count={2} height={220} />
      ) : recs.isError && !all ? (
        <ErrorState
          body={rateLimited ? t('today.rateLimitedEmpty') : undefined}
          onRetry={() => void recs.refetch()}
        />
      ) : today.length === 0 && rows.length === 0 ? (
        <Empty mode={filters.mode} setMode={setMode} />
      ) : (
        <>
          {pick.current ? (
            <MealSpotlight next={pick.next && (() => setSelection(pick.next?.recipe_id ?? null))}>
              {renderMeal(pick.current)}
            </MealSpotlight>
          ) : null}
          {pick.others.length > 0 ? (
            <Button
              label={t(expanded ? 'today.hideOptions' : 'today.moreOptions')}
              variant="ghost"
              onPress={() => setExpanded((value) => !value)}
            />
          ) : null}
          {expanded ? <View style={{ gap: space.md }}>{pick.others.map(renderMeal)}</View> : null}
          {rows.map((row) => (
            <View key={row.key}>
              <SectionTitle>{rowTitle(row, t, exists)}</SectionTitle>
              <FlatList
                horizontal
                data={row.items}
                keyExtractor={(c) => c.impression_id}
                showsHorizontalScrollIndicator={false}
                contentContainerStyle={{ gap: space.md, paddingRight: space.lg }}
                renderItem={({ item }) => (
                  <MiniCard card={model(item)} onPress={() => open(item)} />
                )}
              />
            </View>
          ))}
        </>
      )}

      {controls}
      <Sheet
        visible={!!hideFor}
        onClose={() => setHideFor(null)}
        title={t('today.hideTitle', { title: hideFor?.title ?? '' })}>
        <Txt variant="caption" tone="muted">
          {t('today.hideBody')}
        </Txt>
        {HIDE_REASONS.map((r) => (
          <OptionCard
            key={r}
            title={t(`today.hideReason_${r}`)}
            selected={false}
            onPress={() => {
              const card = hideFor;
              setHideFor(null);
              if (card) void removeWithUndo(card, 'hide', r);
            }}
          />
        ))}
      </Sheet>
    </Screen>
  );
}

function MealSpotlight({ children, next }: { children: ReactNode; next?: () => void }) {
  const { t } = useTranslation();
  const theme = useTheme();
  return (
    <View style={[styles.spotlight, { backgroundColor: theme.primarySoft }]}>
      <Txt accessibilityRole="header" variant="heading">
        {t('today.featuredPick')}
      </Txt>
      {children}
      {next ? <Button variant="secondary" label={t('today.swapPick')} onPress={next} /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  spotlight: { padding: space.md, borderRadius: 24, gap: space.sm },
  controls: { marginTop: space.xl, gap: space.sm },
  quickLinks: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm, alignItems: 'center' },
  targets: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    padding: space.md,
    marginBottom: space.lg,
  },
  skipped: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginTop: space.lg,
  },
});
