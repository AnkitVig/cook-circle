import type { CatalogFoodIn, CookPortionIn, FoodOut, ManualIn } from 'api-client';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useSwitch } from '@/data/cycle2';
import { useCookEvents, useFoodAmount, useFoodSearch, useLogIntake } from '@/data/hooks';
import { isInvalidOptional, localDate, optionalNumber } from '@/features/diary-format';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { displayWithUnit, snapshotNutrient } from '@/lib/nutrition-format';
import { useDebounced } from '@/lib/use-debounced';
import { parseAmount } from '@/ui/format';
import { Banner, ErrorState, SkeletonList, TextField } from '@/ui/kit';
import {
  Button,
  Card,
  Chip,
  ChipRow,
  OptionCard,
  Screen,
  SectionTitle,
  Segmented,
  Stepper,
  Txt,
} from '@/ui/primitives';
import { space } from '@/ui/theme';

type Source = 'cook' | 'food' | 'manual';
type Slot = 'breakfast' | 'lunch' | 'dinner' | 'snack';
const SLOTS: Slot[] = ['breakfast', 'lunch', 'dinner', 'snack'];
const FOOD_UNITS = ['g', 'ml', 'pcs', 'tbsp', 'tsp', 'cup'] as const;

/** Add a private diary entry: a portion of a recent cook, a catalog food, or manual values. */
export default function AddEntryScreen() {
  const { t } = useTranslation();
  const { date = localDate() } = useLocalSearchParams<{ date?: string }>();
  const [source, setSource] = useState<Source>('cook');
  const [slot, setSlot] = useState<Slot | null>(null);
  const log = useLogIntake();
  const barcode = useSwitch('barcode.lookup.enabled');
  // Same entry re-submitted after a timeout reuses the key, so it is logged once (D-158).
  const logKey = useActionKey();

  const common = { local_date: date, meal_slot: slot };
  const submit = async (body: CookPortionIn | ManualIn | CatalogFoodIn) => {
    try {
      await log.mutateAsync({ body, key: logKey.for(signatureOf(body)) });
      logKey.succeeded();
      router.back();
    } catch {
      // Shown by the banner.
    }
  };

  const errorText = log.isError
    ? isApiError(log.error, 'portion_exceeds_batch')
      ? t('diary.exceedsBatch')
      : isApiError(log.error, 'no_conversion')
        ? t('diary.noConversion')
        : isApiError(log.error, 'cook_undone')
          ? t('diary.cookUndone')
          : t('errors.saveFailed')
    : null;

  return (
    <Screen edges={[]}>
      {barcode ? (
        <Button
          variant="secondary"
          icon="🏷️"
          label={t('barcode.scanShort')}
          onPress={() => router.push({ pathname: '/barcode', params: { date } })}
          style={{ marginBottom: space.md }}
        />
      ) : null}
      <Segmented<Source>
        value={source}
        onChange={(s) => {
          setSource(s);
          log.reset();
        }}
        options={[
          { value: 'cook', label: t('diary.fromCook') },
          { value: 'food', label: t('diary.fromFood') },
          { value: 'manual', label: t('diary.manual') },
        ]}
      />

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

      {source === 'cook' ? (
        <FromCook
          busy={log.isPending}
          onLog={(id, portions) =>
            submit({
              kind: 'cook_portion',
              cook_event_id: id,
              portions: String(portions),
              ...common,
            })
          }
        />
      ) : source === 'food' ? (
        <FromFood
          busy={log.isPending}
          onLog={(food, amount, unit) =>
            submit({ kind: 'catalog_food', food_source_id: food.id, amount, unit, ...common })
          }
        />
      ) : (
        <Manual busy={log.isPending} onLog={(v) => submit({ kind: 'manual', ...v, ...common })} />
      )}

      {errorText ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {errorText}
          </Banner>
        </View>
      ) : null}
    </Screen>
  );
}

function FromCook({
  onLog,
  busy,
}: {
  onLog: (id: string, portions: number) => void;
  busy: boolean;
}) {
  const { t } = useTranslation();
  const cooks = useCookEvents(30);
  const [selected, setSelected] = useState<string | null>(null);
  const [portions, setPortions] = useState(1);
  const available = (cooks.data ?? []).filter(
    (c) => c.status === 'confirmed' && Number(c.portions_remaining) > 0,
  );
  const chosen = available.find((c) => c.id === selected);

  if (cooks.isPending) return <SkeletonList count={2} height={70} />;
  if (cooks.isError) return <ErrorState onRetry={() => void cooks.refetch()} />;
  if (available.length === 0) {
    return (
      <Txt tone="muted" style={{ marginTop: space.lg }}>
        {t('diary.noCooks')}
      </Txt>
    );
  }
  return (
    <View style={{ gap: space.sm }}>
      <SectionTitle hint={t('diary.fromCookHint')}>{t('diary.recentCooks')}</SectionTitle>
      <View accessibilityRole="radiogroup" style={{ gap: space.sm }}>
        {available.map((c) => (
          <OptionCard
            key={c.id}
            emoji={c.emoji ?? '🍲'}
            title={c.title}
            description={`${new Date(c.cooked_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })} · ${t('diary.portionsLeft', { count: Number(c.portions_remaining) })}`}
            selected={selected === c.id}
            onPress={() => {
              setSelected(c.id);
              setPortions(Math.min(1, Number(c.portions_remaining)));
            }}
          />
        ))}
      </View>
      {chosen ? (
        <>
          <Stepper
            label={t('cook.portions')}
            value={portions}
            onChange={setPortions}
            step={0.5}
            min={0.5}
            max={Number(chosen.portions_remaining)}
          />
          <Button
            label={t('diary.addEntry')}
            disabled={busy}
            onPress={() => onLog(chosen.id, portions)}
          />
        </>
      ) : null}
    </View>
  );
}

function FromFood({
  onLog,
  busy,
}: {
  onLog: (food: FoodOut, amount: string, unit: string) => void;
  busy: boolean;
}) {
  const { t } = useTranslation();
  const [q, setQ] = useState('');
  const query = useDebounced(q.trim(), 300);
  const foods = useFoodSearch(query);
  const [food, setFood] = useState<FoodOut | null>(null);
  const [amount, setAmount] = useState('100');
  const [unit, setUnit] = useState<string>('g');
  const parsed = parseAmount(amount);
  const preview = useFoodAmount(food?.id ?? null, parsed ? String(parsed) : '', unit);
  const noConversion = isApiError(preview.error, 'no_conversion');

  if (food) {
    const kcal = preview.data ? snapshotNutrient(preview.data.nutrition, 'energy_kcal') : null;
    return (
      <View style={{ gap: space.md, marginTop: space.lg }}>
        <Card style={{ gap: 2 }}>
          <Txt variant="label">{food.description}</Txt>
          <Txt variant="caption" tone="muted">
            {food.source_label}
          </Txt>
        </Card>
        <TextField
          label={t('diary.amount')}
          value={amount}
          onChangeText={setAmount}
          keyboardType="decimal-pad"
          error={parsed === null || parsed <= 0 ? t('kitchen.invalidAmount') : null}
        />
        <View accessibilityRole="radiogroup">
          <ChipRow>
            {FOOD_UNITS.map((u) => (
              <Chip
                key={u}
                mode="radio"
                label={t(`unit.${u}`)}
                selected={unit === u}
                onPress={() => setUnit(u)}
              />
            ))}
          </ChipRow>
        </View>
        {noConversion ? (
          <Banner tone="caution" icon="⚖️">
            <View style={{ gap: space.sm }}>
              <Txt variant="caption">{t('diary.noConversion')}</Txt>
              <Button
                variant="secondary"
                label={t('diary.useGrams')}
                onPress={() => setUnit('g')}
              />
            </View>
          </Banner>
        ) : preview.isError ? (
          <Banner tone="caution" icon="⚠️">
            {t('diary.foodPreviewFailed')}
          </Banner>
        ) : kcal ? (
          <Txt tone="muted">{`${t('recipe.estimate')} ${displayWithUnit('energy_kcal', preview.data?.nutrition.nutrients.energy_kcal?.value)}`}</Txt>
        ) : null}
        <Button
          label={t('diary.addEntry')}
          disabled={busy || parsed === null || parsed <= 0 || noConversion}
          onPress={() => onLog(food, String(parsed), unit)}
        />
        <Button variant="ghost" label={t('diary.chooseOther')} onPress={() => setFood(null)} />
      </View>
    );
  }

  return (
    <View style={{ gap: space.sm, marginTop: space.lg }}>
      <TextField
        label={t('diary.searchFoods')}
        value={q}
        onChangeText={setQ}
        autoCorrect={false}
        autoCapitalize="none"
        placeholder={t('diary.searchPlaceholder')}
        hint={t('diary.searchHint')}
      />
      {query.length >= 2 && foods.isPending ? <SkeletonList count={2} height={70} /> : null}
      {foods.isError ? <ErrorState onRetry={() => void foods.refetch()} /> : null}
      {query.length >= 2 && foods.data?.length === 0 ? (
        <Txt tone="muted">{t('picker.noResults', { query })}</Txt>
      ) : null}
      {(foods.data ?? []).map((f) => (
        <OptionCard
          key={f.id}
          title={f.description}
          description={f.source_label}
          selected={false}
          mode="radio"
          onPress={() => setFood(f)}
        />
      ))}
    </View>
  );
}

function Manual({
  onLog,
  busy,
}: {
  onLog: (v: {
    label: string;
    kcal: string | null;
    protein_g: string | null;
    carb_g: string | null;
    fat_g: string | null;
  }) => void;
  busy: boolean;
}) {
  const { t } = useTranslation();
  const [label, setLabel] = useState('');
  const [values, setValues] = useState({ kcal: '', protein_g: '', carb_g: '', fat_g: '' });
  const fields: { key: keyof typeof values; label: string }[] = [
    { key: 'kcal', label: t('diary.kcalField') },
    { key: 'protein_g', label: t('diary.proteinField') },
    { key: 'carb_g', label: t('diary.carbsField') },
    { key: 'fat_g', label: t('diary.fatField') },
  ];
  const invalid = Object.values(values).some(isInvalidOptional);
  const asText = (v: string) => {
    const n = optionalNumber(v);
    return n === null ? null : String(n);
  };

  return (
    <View style={{ gap: space.md, marginTop: space.lg }}>
      <TextField label={t('diary.labelField')} value={label} onChangeText={setLabel} />
      <Txt variant="caption" tone="muted">
        {t('diary.manualHint')}
      </Txt>
      {fields.map((f) => (
        <TextField
          key={f.key}
          label={f.label}
          value={values[f.key]}
          onChangeText={(v) => setValues((cur) => ({ ...cur, [f.key]: v }))}
          keyboardType="decimal-pad"
          placeholder={t('common.dash')}
          error={isInvalidOptional(values[f.key]) ? t('kitchen.invalidAmount') : null}
        />
      ))}
      <Button
        label={t('diary.addEntry')}
        disabled={busy || invalid || !label.trim()}
        onPress={() =>
          onLog({
            label: label.trim(),
            kcal: asText(values.kcal),
            protein_g: asText(values.protein_g),
            carb_g: asText(values.carb_g),
            fat_g: asText(values.fat_g),
          })
        }
      />
    </View>
  );
}
