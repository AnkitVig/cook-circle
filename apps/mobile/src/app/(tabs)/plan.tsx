import type { PlanItemOut } from 'api-client';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useMealPlan, useSwitch } from '@/data/cycle2';
import { useIsAccount } from '@/features/adapters';
import { localDate, shiftDate } from '@/features/diary-format';
import { groupPlan, reservationSummary, thisWeek } from '@/features/week';
import { Banner, ErrorState, LinkRow, SkeletonList } from '@/ui/kit';
import { Button, EmptyState, Pill, Screen, Txt } from '@/ui/primitives';
import { radius, space, useTheme } from '@/ui/theme';

const dayLabel = (date: string) =>
  new Date(`${date}T12:00:00`).toLocaleDateString(undefined, {
    weekday: 'long',
    month: 'short',
    day: 'numeric',
  });

/**
 * Weekly meal plan (C2-C). Planning softly holds known stock for each meal; it never
 * changes the kitchen (D-120). Cooking a planned meal goes through "I cooked this".
 */
export default function PlanScreen() {
  const { t } = useTranslation();
  const account = useIsAccount();
  const enabled = useSwitch('planning.enabled');
  const [week, setWeek] = useState(thisWeek());
  const plan = useMealPlan(week);

  if (!account || !enabled) {
    return (
      <Screen>
        <Txt variant="display" accessibilityRole="header">
          {t('plan.title')}
        </Txt>
        <EmptyState
          emoji="🗓️"
          title={t('plan.unavailableTitle')}
          body={t('plan.unavailableBody')}
        />
      </Screen>
    );
  }

  const items = plan.data?.items ?? [];
  const today = localDate();
  const days = groupPlan(items, week);
  const weekLabel = t('plan.weekOf', { date: dayLabel(week) });

  return (
    <Screen refreshing={plan.isRefetching} onRefresh={() => void plan.refetch()}>
      <Txt variant="display" accessibilityRole="header">
        {t('plan.title')}
      </Txt>
      <View style={{ marginTop: space.sm }}>
        <Banner icon="ℹ️">{t('plan.noStockChange')}</Banner>
      </View>

      <View style={styles.weekRow}>
        <Button
          variant="ghost"
          label="‹"
          accessibilityLabel={t('plan.prevWeek')}
          onPress={() => setWeek(shiftDate(week, -7))}
        />
        <Txt
          variant="heading"
          style={{ flex: 1, textAlign: 'center' }}
          accessibilityLiveRegion="polite">
          {weekLabel}
        </Txt>
        <Button
          variant="ghost"
          label="›"
          accessibilityLabel={t('plan.nextWeek')}
          onPress={() => setWeek(shiftDate(week, 7))}
        />
      </View>

      <View style={{ gap: space.sm, marginBottom: space.lg }}>
        <LinkRow
          emoji="🛒"
          title={t('shopping.title')}
          value={t('shopping.linkValue')}
          onPress={() => router.push({ pathname: '/shopping', params: { week } })}
        />
        <LinkRow
          emoji="🥡"
          title={t('leftovers.title')}
          value={t('leftovers.linkValue')}
          onPress={() => router.push('/leftovers')}
        />
      </View>

      {plan.isPending ? (
        <SkeletonList count={3} height={90} />
      ) : plan.isError ? (
        <ErrorState onRetry={() => void plan.refetch()} />
      ) : (
        <View style={{ gap: space.lg }}>
          {items.length === 0 ? <Banner icon="🗓️">{t('plan.emptyWeek')}</Banner> : null}
          {days.map((d) => {
            const dayItems = d.slots.flatMap((s) => s.items);
            return (
              <View key={d.date} style={{ gap: space.sm }}>
                <Txt
                  variant="label"
                  tone={d.date === today ? 'primary' : 'muted'}
                  accessibilityRole="header">
                  {`${dayLabel(d.date)}${d.date === today ? ` · ${t('diary.today')}` : ''}`}
                </Txt>
                {dayItems.length === 0 ? (
                  <Txt variant="caption" tone="muted">
                    {t('plan.nothingPlanned')}
                  </Txt>
                ) : (
                  d.slots
                    .filter((s) => s.items.length > 0)
                    .flatMap((s) =>
                      s.items.map((item) => <PlanItemRow key={item.id} item={item} week={week} />),
                    )
                )}
              </View>
            );
          })}
        </View>
      )}

      <Button
        icon="➕"
        label={t('plan.addFromToday')}
        accessibilityLabel={t('plan.addFromToday')}
        onPress={() => router.navigate('/')}
        style={{ marginTop: space.xl }}
        accessibilityHint={t('plan.addFromTodayHint')}
      />
    </Screen>
  );
}

function PlanItemRow({ item, week }: { item: PlanItemOut; week: string }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const summary = reservationSummary(item.reservations);
  const servings = Number(item.servings);
  const statusText =
    item.status === 'planned'
      ? summary.short + summary.missing > 0
        ? t('plan.needsShopping', { count: summary.short + summary.missing })
        : t('plan.allHeld')
      : t(`plan.status_${item.status}`);
  const label = [
    t(`diary.slot_${item.meal_slot}`),
    item.title,
    t('common.servings', { count: servings }),
    statusText,
  ].join(', ');
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityHint={t('plan.itemHint')}
      onPress={() => router.push({ pathname: '/plan/[id]', params: { id: item.id, week } })}
      style={({ pressed }) => [
        styles.item,
        {
          backgroundColor: pressed ? theme.surfaceAlt : theme.surface,
          borderColor: theme.border,
          opacity: item.status === 'skipped' ? 0.6 : 1,
        },
      ]}>
      <Text style={{ fontSize: 26 }} accessible={false}>
        {item.emoji ?? '🍽️'}
      </Text>
      <View style={{ flex: 1, gap: 2 }}>
        <Txt variant="caption" tone="muted">
          {t(`diary.slot_${item.meal_slot}`)}
        </Txt>
        <Txt variant="label">{item.title}</Txt>
        <Txt variant="caption" tone="muted">
          {t('common.servings', { count: servings })}
        </Txt>
      </View>
      <Pill
        tone={
          item.status === 'cooked'
            ? 'success'
            : item.status === 'skipped'
              ? 'neutral'
              : summary.short + summary.missing > 0
                ? 'caution'
                : 'primary'
        }
        label={statusText}
      />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  weekRow: { flexDirection: 'row', alignItems: 'center', marginVertical: space.md },
  item: {
    minHeight: 64,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    padding: space.md,
    borderRadius: radius.md,
    borderWidth: 1,
  },
});
