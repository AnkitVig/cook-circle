import type { ReservationLine } from 'api-client';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, Text, View } from 'react-native';

import { useDeletePlanItem, useMealPlan, useUpdatePlanItem } from '@/data/cycle2';
import { ReservationList } from '@/features/reservation-list';
import { thisWeek } from '@/features/week';
import { isApiError } from '@/lib/api-error';
import { Banner, SkeletonList } from '@/ui/kit';
import { Button, EmptyState, Screen, SectionTitle, Stepper, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** One planned meal: what it holds, and the actions on it (D-120..D-122). */
export default function PlanItemScreen() {
  const { t } = useTranslation();
  const { id, week = thisWeek() } = useLocalSearchParams<{ id: string; week?: string }>();
  const plan = useMealPlan(week);
  const update = useUpdatePlanItem();
  const remove = useDeletePlanItem();
  const [over, setOver] = useState<{ lines: ReservationLine[]; servings: number } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const item = plan.data?.items.find((i) => i.id === id);
  const [servings, setServings] = useState<number | null>(null);

  if (plan.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={2} />
      </Screen>
    );
  }
  if (!item) {
    return (
      <Screen edges={[]}>
        <EmptyState emoji="🤔" title={t('plan.itemGone')} body="" />
      </Screen>
    );
  }

  const current = servings ?? Number(item.servings);
  const planned = item.status === 'planned';

  const patch = async (
    p: { servings?: number; status?: 'planned' | 'skipped' },
    partial = false,
  ) => {
    setNotice(null);
    try {
      await update.mutateAsync({
        id: item.id,
        patch: {
          expected_version: item.version,
          servings: p.servings !== undefined ? String(p.servings) : undefined,
          status: p.status,
          accept_partial: partial,
        },
      });
      setOver(null);
      setServings(null);
    } catch (e) {
      if (isApiError(e, 'over_reservation')) {
        setOver({
          lines: (e.body.lines as ReservationLine[]) ?? [],
          servings: p.servings ?? current,
        });
      } else if (isApiError(e, 'stale_version')) {
        setNotice(t('plan.staleNotice'));
        setServings(null);
      } else {
        setNotice(t('errors.saveFailed'));
      }
    }
  };

  const confirmRemove = () =>
    Alert.alert(t('plan.removeTitle'), t('plan.removeBody'), [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('common.remove'),
        style: 'destructive',
        onPress: async () => {
          try {
            await remove.mutateAsync({ id: item.id });
            router.back();
          } catch {
            setNotice(t('errors.saveFailed'));
          }
        },
      },
    ]);

  return (
    <Screen edges={[]}>
      <View style={{ flexDirection: 'row', gap: space.md, alignItems: 'center' }}>
        <Text style={{ fontSize: 44 }} accessible={false}>
          {item.emoji ?? '🍽️'}
        </Text>
        <View style={{ flex: 1 }}>
          <Txt variant="title" accessibilityRole="header">
            {item.title}
          </Txt>
          <Txt tone="muted">
            {`${new Date(`${item.planned_on}T12:00:00`).toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric' })} · ${t(`diary.slot_${item.meal_slot}`)} · ${t(`plan.status_${item.status}`)}`}
          </Txt>
        </View>
      </View>

      <View style={{ marginTop: space.md }}>
        <Banner icon="ℹ️">{t('plan.noStockChange')}</Banner>
      </View>
      {notice ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {notice}
          </Banner>
        </View>
      ) : null}

      {over ? (
        <View style={{ gap: space.sm, marginTop: space.lg }}>
          <Txt variant="heading">{t('plan.overTitle')}</Txt>
          <Txt tone="muted">{t('plan.overBody')}</Txt>
          <ReservationList lines={over.lines} />
          <Button
            label={t('plan.reserveWhatsLeft')}
            accessibilityHint={t('plan.reserveWhatsLeftHint')}
            disabled={update.isPending}
            onPress={() => patch({ servings: over.servings }, true)}
          />
          <Button variant="ghost" label={t('common.cancel')} onPress={() => setOver(null)} />
        </View>
      ) : null}

      {planned ? (
        <>
          <SectionTitle>{t('recipe.servingsLabel')}</SectionTitle>
          <Stepper
            label={t('recipe.servingsLabel')}
            value={current}
            onChange={setServings}
            min={1}
            max={24}
          />
          {servings !== null && servings !== Number(item.servings) ? (
            <Button
              variant="secondary"
              label={t('plan.updateServings')}
              disabled={update.isPending}
              onPress={() => patch({ servings })}
              style={{ marginTop: space.sm }}
            />
          ) : null}
          <SectionTitle hint={t('plan.holdsHint')}>{t('plan.holds')}</SectionTitle>
          <ReservationList lines={item.reservations} />
        </>
      ) : null}

      <View style={{ gap: space.sm, marginTop: space.xl }}>
        {planned && item.recipe_id ? (
          <Button
            icon="👩‍🍳"
            label={t('recipe.cooked')}
            onPress={() =>
              router.push({
                pathname: '/cook/[id]',
                params: {
                  id: item.recipe_id!,
                  version: item.recipe_version_id,
                  servings: String(Number(item.servings)),
                  planItem: item.id,
                },
              })
            }
          />
        ) : null}
        {item.recipe_id ? (
          <Button
            variant="secondary"
            label={t('plan.openRecipe')}
            onPress={() =>
              router.push({
                pathname: '/recipe/[id]',
                params: { id: item.recipe_id!, servings: String(Number(item.servings)) },
              })
            }
          />
        ) : null}
        {item.status !== 'cooked' ? (
          <Button
            variant="ghost"
            label={planned ? t('plan.skip') : t('plan.unskip')}
            accessibilityHint={planned ? t('plan.skipHint') : undefined}
            disabled={update.isPending}
            onPress={() => patch({ status: planned ? 'skipped' : 'planned' })}
          />
        ) : null}
        <Button variant="danger" label={t('plan.remove')} onPress={confirmRemove} />
      </View>
    </Screen>
  );
}
