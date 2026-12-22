import type { IntakeOut, IntakePatch } from 'api-client';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, View } from 'react-native';

import { useDeleteIntake, useIntakeDay, useUpdateIntake } from '@/data/hooks';
import { isInvalidOptional, localDate, optionalNumber } from '@/features/diary-format';
import { isApiError } from '@/lib/api-error';
import { CORE_NUTRIENTS, DASH, parseNutrient, snapshotNutrient } from '@/lib/nutrition-format';
import { Banner, SkeletonList, TextField } from '@/ui/kit';
import {
  Button,
  Card,
  Chip,
  ChipRow,
  EmptyState,
  Screen,
  SectionTitle,
  Stepper,
  Txt,
} from '@/ui/primitives';
import { space } from '@/ui/theme';

type Slot = 'breakfast' | 'lunch' | 'dinner' | 'snack';
const SLOTS: Slot[] = ['breakfast', 'lunch', 'dinner', 'snack'];
const FIELD: Record<string, 'kcal' | 'protein_g' | 'carb_g' | 'fat_g'> = {
  energy_kcal: 'kcal',
  protein_g: 'protein_g',
  carb_g: 'carb_g',
  fat_g: 'fat_g',
};

export default function EditEntryScreen() {
  const { id, date = localDate() } = useLocalSearchParams<{ id: string; date?: string }>();
  const { entries } = useIntakeDay(date);
  const { t } = useTranslation();
  if (entries.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={1} />
      </Screen>
    );
  }
  const entry = entries.data?.find((e) => e.id === id);
  if (!entry) {
    return (
      <Screen edges={[]}>
        <EmptyState emoji="🤔" title={t('diary.entryGone')} body="" />
      </Screen>
    );
  }
  return <EntryForm entry={entry} />;
}

function rawValue(nutrition: unknown, code: string): string {
  const n = (nutrition as { nutrients?: Record<string, { value?: unknown } | null> })?.nutrients?.[
    code
  ];
  const v = parseNutrient(n?.value);
  return v === null ? '' : String(v);
}

function EntryForm({ entry }: { entry: IntakeOut }) {
  const { t } = useTranslation();
  const update = useUpdateIntake();
  const remove = useDeleteIntake();
  const [slot, setSlot] = useState<Slot | null>((entry.meal_slot as Slot | null) ?? null);
  const [portions, setPortions] = useState(Number(entry.quantity) || 1);
  const [label, setLabel] = useState(entry.label);
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(CORE_NUTRIENTS.map((c) => [c, rawValue(entry.nutrition, c)])),
  );
  const manual = entry.kind === 'manual';
  const kcal = snapshotNutrient(entry.nutrition, 'energy_kcal');
  const kcalText = kcal === DASH ? DASH : `${kcal}\u00a0kcal`;
  const invalid = manual && Object.values(values).some(isInvalidOptional);

  const save = async () => {
    const patch: IntakePatch = { meal_slot: slot };
    if (entry.kind === 'cook_portion') patch.portions = String(portions);
    if (manual) {
      patch.label = label.trim() || entry.label;
      for (const code of CORE_NUTRIENTS) {
        const n = optionalNumber(values[code]);
        // Cleared stays unknown (null), never 0.
        patch[FIELD[code]] = n === null ? null : String(n);
      }
    }
    try {
      await update.mutateAsync({ id: entry.id, patch });
      router.back();
    } catch {
      // Banner below.
    }
  };

  const confirmDelete = () =>
    Alert.alert(t('diary.deleteConfirm'), t('diary.deleteBody'), [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('common.delete'),
        style: 'destructive',
        onPress: async () => {
          try {
            await remove.mutateAsync({ id: entry.id });
            router.back();
          } catch {
            // Banner below.
          }
        },
      },
    ]);

  const error = update.error ?? remove.error;
  const errorText = error
    ? isApiError(error, 'portion_exceeds_batch')
      ? t('diary.exceedsBatch')
      : isApiError(error, 'cook_undone') || isApiError(error, 'cook_unavailable')
        ? t('diary.cookUndone')
        : t('errors.saveFailed')
    : null;

  return (
    <Screen edges={[]}>
      <Card style={{ gap: 2 }}>
        <Txt variant="heading">{entry.label}</Txt>
        <Txt variant="caption" tone="muted">
          {`${kcalText} · ${t(`diary.kind_${entry.kind}`)}`}
        </Txt>
      </Card>

      <SectionTitle>{t('diary.mealSlot')}</SectionTitle>
      <View accessibilityRole="radiogroup">
        <ChipRow>
          {SLOTS.map((s) => (
            <Chip
              key={s}
              mode="radio"
              label={t(`diary.slot_${s}`)}
              selected={slot === s}
              onPress={() => setSlot(slot === s ? null : s)}
            />
          ))}
        </ChipRow>
      </View>

      {entry.kind === 'cook_portion' ? (
        <View style={{ marginTop: space.lg }}>
          <Stepper
            label={t('cook.portions')}
            value={portions}
            onChange={setPortions}
            step={0.5}
            min={0.5}
            max={24}
          />
        </View>
      ) : null}

      {manual ? (
        <View style={{ gap: space.md, marginTop: space.lg }}>
          <TextField label={t('diary.labelField')} value={label} onChangeText={setLabel} />
          {CORE_NUTRIENTS.map((code) => (
            <TextField
              key={code}
              label={t(`diary.field_${code}`)}
              value={values[code]}
              onChangeText={(v) => setValues((cur) => ({ ...cur, [code]: v }))}
              keyboardType="decimal-pad"
              placeholder={t('common.dash')}
              error={isInvalidOptional(values[code]) ? t('kitchen.invalidAmount') : null}
            />
          ))}
        </View>
      ) : null}

      {entry.kind === 'catalog_food' ? (
        <Txt variant="caption" tone="muted" style={{ marginTop: space.md }}>
          {t('diary.catalogEditHint')}
        </Txt>
      ) : null}

      {errorText ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {errorText}
          </Banner>
        </View>
      ) : null}

      <View style={{ gap: space.sm, marginTop: space.xl }}>
        <Button label={t('common.save')} onPress={save} disabled={invalid || update.isPending} />
        <Button
          variant="danger"
          label={t('common.delete')}
          onPress={confirmDelete}
          disabled={remove.isPending}
        />
      </View>
    </Screen>
  );
}
