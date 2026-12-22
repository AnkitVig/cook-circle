import type { IntakeOut } from 'api-client';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useCommunityAvailable } from '@/data/community';
import { useSwitch } from '@/data/cycle2';
import { useIntakeDay } from '@/data/hooks';
import { useIsAccount, useProfileSource } from '@/features/adapters';
import { dayTotal, entryKcal, localDate, shiftDate } from '@/features/diary-format';
import { accountsAvailable } from '@/lib/env';
import { CORE_NUTRIENTS, DASH, progressFraction } from '@/lib/nutrition-format';
import { useSessionStore } from '@/store/session-store';
import { Banner, ErrorState, SkeletonList } from '@/ui/kit';
import { Button, Card, EmptyState, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { radius, space, useTheme } from '@/ui/theme';

/**
 * Private food diary (FR-09, E06-T05). Totals are "based on logged food" only; colours stay
 * neutral (no red, no "over", no praise for eating less); targets appear only when set.
 */
export default function DiaryScreen() {
  return useIsAccount() ? <AccountDiary /> : <GuestDiary />;
}

function GuestDiary() {
  const { t } = useTranslation();
  const setMode = useSessionStore((s) => s.setMode);
  return (
    <Screen>
      <Txt variant="display" accessibilityRole="header">
        {t('diary.title')}
      </Txt>
      <EmptyState emoji="🔒" title={t('diary.guestTitle')} body={t('diary.guestBody')}>
        {accountsAvailable ? (
          <Button
            label={t('diary.guestAction')}
            onPress={() => {
              setMode('undecided');
              router.replace('/welcome');
            }}
          />
        ) : null}
      </EmptyState>
    </Screen>
  );
}

const LABEL: Record<string, string> = {
  energy_kcal: 'recipe.calories',
  protein_g: 'recipe.protein',
  carb_g: 'recipe.carbs',
  fat_g: 'recipe.fat',
};

function AccountDiary() {
  const { t } = useTranslation();
  const theme = useTheme();
  const community = useCommunityAvailable();
  const posting = useSwitch('social.posting.enabled');
  const today = localDate();
  const [date, setDate] = useState(today);
  const { summary, entries } = useIntakeDay(date);
  const { targets } = useProfileSource();

  const target: Record<string, number | null> =
    targets.mode === 'custom'
      ? {
          energy_kcal: targets.kcal,
          protein_g: targets.proteinG,
          carb_g: targets.carbsG,
          fat_g: targets.fatG,
        }
      : {};

  const dayLabel =
    date === today
      ? t('diary.today')
      : date === shiftDate(today, -1)
        ? t('diary.yesterday')
        : new Date(`${date}T12:00:00`).toLocaleDateString(undefined, {
            weekday: 'long',
            month: 'long',
            day: 'numeric',
          });

  const loading = summary.isPending || entries.isPending;
  const failed = summary.isError || entries.isError;
  const list = (entries.data ?? []).filter((e) => e.status === 'active');
  const calories = dayTotal(summary.data?.nutrients ?? {}, 'energy_kcal').total;

  return (
    <Screen
      refreshing={summary.isRefetching || entries.isRefetching}
      onRefresh={() => {
        void summary.refetch();
        void entries.refetch();
      }}>
      <Txt variant="display" accessibilityRole="header">
        {t('diary.title')}
      </Txt>
      <Txt variant="caption" tone="muted">{`🔒 ${t('diary.privateNote')}`}</Txt>

      <View style={styles.dateRow}>
        <Button
          variant="ghost"
          label="‹"
          accessibilityLabel={t('diary.prevDay')}
          onPress={() => setDate(shiftDate(date, -1))}
        />
        <Txt
          variant="heading"
          style={{ flex: 1, textAlign: 'center' }}
          accessibilityLiveRegion="polite">
          {dayLabel}
        </Txt>
        <Button
          variant="ghost"
          label="›"
          accessibilityLabel={t('diary.nextDay')}
          disabled={date >= today}
          onPress={() => setDate(shiftDate(date, 1))}
        />
      </View>

      {loading ? (
        <SkeletonList count={2} />
      ) : failed ? (
        <ErrorState
          onRetry={() => {
            void summary.refetch();
            void entries.refetch();
          }}
        />
      ) : (
        <>
          <Card style={{ gap: space.md }}>
            <View
              accessible
              accessibilityLabel={t('diary.energySummary', { value: calories })}
              style={styles.energy}>
              <Txt variant="label" tone="muted">
                {t('diary.loggedEnergy')}
              </Txt>
              <Txt variant="display" style={{ fontVariant: ['tabular-nums'] }}>
                {calories === DASH ? DASH : `${calories} kcal`}
              </Txt>
            </View>
            <Txt variant="caption" tone="muted">
              {t('diary.basedOnLogged')}
            </Txt>
            {CORE_NUTRIENTS.map((code) => {
              const total = dayTotal(summary.data?.nutrients ?? {}, code);
              const goal = target[code] ?? null;
              const frac =
                goal !== null ? progressFraction(summary.data?.nutrients[code]?.total, goal) : null;
              const unit = code === 'energy_kcal' ? 'kcal' : 'g';
              const value = total.total === DASH ? DASH : `${total.total} ${unit}`;
              const label =
                goal !== null ? t('diary.ofTarget', { value, target: `${goal} ${unit}` }) : value;
              return (
                <View
                  key={code}
                  accessible
                  accessibilityLabel={`${t(LABEL[code])}: ${label}`}
                  style={{ gap: 4 }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                    <Txt variant="label">{t(LABEL[code])}</Txt>
                    <Txt tone="muted" style={{ fontVariant: ['tabular-nums'] }}>
                      {label}
                    </Txt>
                  </View>
                  {/* Only when the fraction is known: an unknown total never looks like 0. */}
                  {frac !== null ? (
                    <View style={[styles.track, { backgroundColor: theme.neutralSoft }]}>
                      {/* Neutral colour at every level; capped at full, never an "over" state. */}
                      <View
                        style={[
                          styles.fill,
                          {
                            width: `${Math.round(frac * 100)}%`,
                            backgroundColor: theme.textMuted,
                          },
                        ]}
                      />
                    </View>
                  ) : null}
                </View>
              );
            })}
            {summary.data?.is_partial ? <Banner icon="ℹ️">{t('diary.partial')}</Banner> : null}
          </Card>

          <SectionTitle>{t('diary.entries')}</SectionTitle>
          {list.length === 0 ? (
            <Txt tone="muted">{t('diary.empty')}</Txt>
          ) : (
            <View style={{ gap: space.sm }}>
              {list.map((e) => (
                <EntryRow key={e.id} entry={e} date={date} />
              ))}
            </View>
          )}
        </>
      )}

      <Button
        icon="➕"
        label={t('diary.add')}
        onPress={() => router.push({ pathname: '/diary/add', params: { date } })}
        style={{ marginTop: space.xl }}
      />
      {community && posting && date === today ? (
        <Button
          variant="secondary"
          label={t('diary.shareFoodUpdate')}
          accessibilityHint={t('community.foodUpdatePrivacy')}
          onPress={() =>
            router.push({ pathname: '/community/compose', params: { kind: 'update' } })
          }
          style={{ marginTop: space.sm }}
        />
      ) : null}
    </Screen>
  );
}

function EntryRow({ entry, date }: { entry: IntakeOut; date: string }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const kcal = entryKcal(entry.nutrition);
  const kcalText = kcal === DASH ? DASH : `${kcal} kcal`;
  const amount =
    entry.kind === 'cook_portion'
      ? t('diary.portions', { count: Number(entry.quantity) })
      : entry.kind === 'catalog_food'
        ? `${Number(entry.quantity)} ${entry.unit}`
        : '';
  const slot = entry.meal_slot ? t(`diary.slot_${entry.meal_slot}`) : '';
  const meta = [slot, amount].filter(Boolean).join(' · ');
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${entry.label}, ${meta}, ${kcalText}`}
      accessibilityHint={t('diary.editTitle')}
      onPress={() => router.push({ pathname: '/diary/[id]', params: { id: entry.id, date } })}
      style={({ pressed }) => [
        styles.entry,
        { backgroundColor: pressed ? theme.surfaceAlt : theme.surface, borderColor: theme.border },
      ]}>
      <Text style={{ fontSize: 22 }} accessible={false}>
        {entry.kind === 'cook_portion' ? '🍲' : entry.kind === 'catalog_food' ? '🥣' : '✏️'}
      </Text>
      <View style={{ flex: 1, gap: 2 }}>
        <Txt variant="label">{entry.label}</Txt>
        {meta ? (
          <Txt variant="caption" tone="muted">
            {meta}
          </Txt>
        ) : null}
      </View>
      <Txt tone="muted" style={{ fontVariant: ['tabular-nums'] }}>
        {kcalText}
      </Txt>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  energy: { gap: space.xs },
  dateRow: { flexDirection: 'row', alignItems: 'center', marginVertical: space.md },
  track: { height: 6, borderRadius: 3, overflow: 'hidden' },
  fill: { height: 6, borderRadius: 3 },
  entry: {
    minHeight: 60,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    padding: space.md,
    borderRadius: radius.md,
    borderWidth: 1,
  },
});
