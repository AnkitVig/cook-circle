import type { PlanItemCreate, ReservationLine } from 'api-client';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useAddPlanItem } from '@/data/cycle2';
import { localDate, shiftDate } from '@/features/diary-format';
import { ReservationList } from '@/features/reservation-list';
import { MEAL_SLOTS, weekStartOf, type MealSlot } from '@/features/week';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { Banner } from '@/ui/kit';
import { Button, Chip, ChipRow, Screen, SectionTitle, Stepper, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

const DAYS_AHEAD = 14;

/** "Plan this": choose a day, meal and servings. Reserves known stock; never changes it. */
export default function AddToPlanScreen() {
  const { t } = useTranslation();
  const params = useLocalSearchParams<{ recipeId: string; title?: string; servings?: string }>();
  const today = localDate();
  const days = Array.from({ length: DAYS_AHEAD }, (_, i) => shiftDate(today, i));
  const [day, setDay] = useState<string | null>(null);
  const [slot, setSlot] = useState<MealSlot>('dinner');
  const [servings, setServings] = useState(Math.max(1, Number(params.servings) || 2));
  const [over, setOver] = useState<ReservationLine[] | null>(null);
  const add = useAddPlanItem();
  const key = useActionKey();

  const submit = async (acceptPartial: boolean) => {
    if (!day) return;
    const body: PlanItemCreate = {
      planned_on: day,
      meal_slot: slot,
      recipe_id: params.recipeId,
      servings: String(servings),
      accept_partial: acceptPartial,
    };
    const weekStart = weekStartOf(day);
    try {
      await add.mutateAsync({ weekStart, body, key: key.for(signatureOf([weekStart, body])) });
      key.succeeded();
      router.back();
    } catch (e) {
      if (isApiError(e, 'over_reservation')) setOver((e.body.lines as ReservationLine[]) ?? []);
    }
  };

  const failed = add.isError && !isApiError(add.error, 'over_reservation');

  return (
    <Screen
      edges={[]}
      footer={
        <View style={{ paddingBottom: space.sm, gap: space.sm }}>
          {over ? (
            <>
              <Button
                label={t('plan.reserveWhatsLeft')}
                accessibilityHint={t('plan.reserveWhatsLeftHint')}
                disabled={add.isPending}
                onPress={() => submit(true)}
              />
              <Button variant="ghost" label={t('common.cancel')} onPress={() => setOver(null)} />
            </>
          ) : (
            <Button
              label={t('plan.addAction')}
              disabled={!day || add.isPending}
              onPress={() => submit(false)}
            />
          )}
        </View>
      }>
      {params.title ? (
        <Txt variant="title" accessibilityRole="header">
          {params.title}
        </Txt>
      ) : null}
      <View style={{ marginTop: space.md }}>
        <Banner icon="ℹ️">{t('plan.noStockChange')}</Banner>
      </View>

      {over ? (
        <View style={{ gap: space.sm, marginTop: space.lg }}>
          <Txt variant="heading">{t('plan.overTitle')}</Txt>
          <Txt tone="muted">{t('plan.overBody')}</Txt>
          <ReservationList lines={over} />
        </View>
      ) : (
        <>
          <SectionTitle>{t('plan.day')}</SectionTitle>
          <View accessibilityRole="radiogroup">
            <ChipRow>
              {days.map((d) => (
                <Chip
                  key={d}
                  mode="radio"
                  label={
                    d === today
                      ? t('diary.today')
                      : new Date(`${d}T12:00:00`).toLocaleDateString(undefined, {
                          weekday: 'short',
                          month: 'short',
                          day: 'numeric',
                        })
                  }
                  selected={day === d}
                  onPress={() => setDay(d)}
                />
              ))}
            </ChipRow>
          </View>
          <SectionTitle>{t('plan.meal')}</SectionTitle>
          <View accessibilityRole="radiogroup">
            <ChipRow>
              {MEAL_SLOTS.map((s) => (
                <Chip
                  key={s}
                  mode="radio"
                  label={t(`diary.slot_${s}`)}
                  selected={slot === s}
                  onPress={() => setSlot(s)}
                />
              ))}
            </ChipRow>
          </View>
          <SectionTitle>{t('recipe.servingsLabel')}</SectionTitle>
          <Stepper
            label={t('recipe.servingsLabel')}
            value={servings}
            onChange={setServings}
            min={1}
            max={24}
          />
        </>
      )}
      {failed ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {t('errors.saveFailed')}
          </Banner>
        </View>
      ) : null}
    </Screen>
  );
}
