import { router, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { getIngredient } from '@/domain/catalog';
import { planDeductions, round3, scaleIngredients } from '@/domain/kitchen';
import { RECIPE_BY_ID } from '@/domain/recipes';
import type { Deduction } from '@/domain/types';
import { useAppStore } from '@/store/app-store';
import { formatQty, parseAmount } from '@/ui/format';
import { Button, Card, EmptyState, Screen, Txt } from '@/ui/primitives';
import { radius, space, useTheme } from '@/ui/theme';

/**
 * "I cooked this" review (FR-08): the cook confirms what was actually used.
 * Nothing changes until "Update my kitchen", and no intake is logged.
 */
export default function CookReviewScreen() {
  const { t } = useTranslation();
  const { id, servings: servingsParam } = useLocalSearchParams<{ id: string; servings?: string }>();
  const recipe = RECIPE_BY_ID.get(id);
  const servings = Math.max(1, Number(servingsParam) || recipe?.servings || 1);
  const pantry = useAppStore((s) => s.pantry);
  const confirmCook = useAppStore((s) => s.confirmCook);
  const undoCook = useAppStore((s) => s.undoCook);

  const scaled = useMemo(
    () => (recipe ? scaleIngredients(recipe, servings) : []),
    [recipe, servings],
  );
  const [text, setText] = useState<Record<string, string>>(() =>
    Object.fromEntries(scaled.map((ri) => [ri.ingredientId, String(round3(ri.amount))])),
  );
  const [done, setDone] = useState<{ cookId: string; plan: Deduction[]; undone: boolean } | null>(
    null,
  );

  if (!recipe) return <EmptyState emoji="🤔" title={t('recipe.notFound')} body="" />;

  const used = Object.fromEntries(
    scaled.map((ri) => [ri.ingredientId, parseAmount(text[ri.ingredientId] ?? '')]),
  );
  const invalid = Object.values(used).some((v) => v === null);
  const plan = invalid
    ? []
    : planDeductions(recipe, servings, pantry, used as Record<string, number>);

  if (done) {
    const changed = done.plan.filter(
      (d) => d.status === 'deducted' || d.status === 'insufficient',
    ).length;
    const verify = done.plan.filter((d) => d.status === 'verify_remaining').length;
    return (
      <Screen edges={[]}>
        <EmptyState
          emoji={done.undone ? '↩️' : '✅'}
          title={done.undone ? t('common.undo') : t('cook.doneTitle')}
          body={
            done.undone
              ? t('cook.undone')
              : changed > 0
                ? t('cook.doneBody', { count: changed })
                : t('cook.doneBodyNone')
          }>
          {!done.undone && verify > 0 ? (
            <Txt tone="caution" style={{ textAlign: 'center' }}>
              {t('cook.verifyLater', { count: verify })}
            </Txt>
          ) : null}
          <Button label={t('common.done')} onPress={() => router.dismissAll()} />
          {!done.undone ? (
            <Button
              variant="secondary"
              label={t('common.undo')}
              onPress={() => {
                undoCook(done.cookId);
                setDone({ ...done, undone: true });
              }}
            />
          ) : null}
        </EmptyState>
      </Screen>
    );
  }

  const confirm = () => {
    const cookId = confirmCook(recipe.id, servings, plan);
    setDone({ cookId, plan, undone: false });
  };

  return (
    <Screen
      edges={[]}
      footer={
        <View style={{ paddingBottom: space.sm }}>
          <Button label={t('cook.confirm')} onPress={confirm} disabled={invalid} />
        </View>
      }>
      <Txt variant="heading">{`${recipe.emoji} ${recipe.name} · ${t('common.servings', { count: servings })}`}</Txt>
      <Txt tone="muted" style={{ marginTop: space.sm, marginBottom: space.lg }}>
        {t('cook.body')}
      </Txt>
      <View style={{ gap: space.sm }}>
        {scaled.map((ri) => {
          const d = plan.find((p) => p.ingredientId === ri.ingredientId);
          return (
            <UsedRow
              key={ri.ingredientId}
              ingredientId={ri.ingredientId}
              unit={ri.unit}
              defaultAmount={round3(ri.amount)}
              value={text[ri.ingredientId] ?? ''}
              onChange={(v) => setText((cur) => ({ ...cur, [ri.ingredientId]: v }))}
              deduction={d}
            />
          );
        })}
      </View>
    </Screen>
  );
}

function UsedRow({
  ingredientId,
  unit,
  defaultAmount,
  value,
  onChange,
  deduction,
}: {
  ingredientId: string;
  unit: Deduction['unit'];
  defaultAmount: number;
  value: string;
  onChange: (v: string) => void;
  deduction: Deduction | undefined;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const ingredient = getIngredient(ingredientId);
  const skipped = parseAmount(value) === 0;
  const invalid = parseAmount(value) === null;

  let effect = '';
  if (deduction) {
    effect = t(`cook.effect_${deduction.status}`, {
      before: deduction.before === null ? '' : formatQty(deduction.before, deduction.unit),
      after: deduction.after === null ? '' : formatQty(deduction.after, deduction.unit),
    });
  }
  const tone =
    deduction?.status === 'insufficient' || deduction?.status === 'verify_remaining'
      ? 'caution'
      : 'muted';

  return (
    <Card style={[styles.row, skipped && { opacity: 0.6 }]}>
      <Text style={{ fontSize: 24 }}>{ingredient.emoji}</Text>
      <View style={{ flex: 1, gap: 2 }}>
        <Txt variant="label">{ingredient.name}</Txt>
        <Txt variant="caption" tone={invalid ? 'caution' : tone}>
          {invalid ? t('kitchen.invalidAmount') : effect}
        </Txt>
      </View>
      <View style={styles.inputWrap}>
        <TextInput
          value={value}
          onChangeText={onChange}
          keyboardType="decimal-pad"
          selectTextOnFocus
          accessibilityLabel={`${ingredient.name}, ${t('kitchen.amountLabel')} ${unit}`}
          style={[
            styles.input,
            {
              borderColor: invalid ? theme.caution : theme.border,
              color: theme.text,
              backgroundColor: theme.bg,
            },
          ]}
        />
        <Txt variant="caption" tone="muted">
          {unit}
        </Txt>
      </View>
      <Pressable
        accessibilityRole="checkbox"
        accessibilityState={{ checked: skipped }}
        accessibilityLabel={`${t('cook.didntUse')}: ${ingredient.name}`}
        onPress={() => onChange(skipped ? String(defaultAmount) : '0')}
        hitSlop={8}
        style={[
          styles.skip,
          {
            borderColor: skipped ? theme.primary : theme.border,
            backgroundColor: skipped ? theme.primarySoft : 'transparent',
          },
        ]}>
        <Text
          style={{
            color: skipped ? theme.primary : theme.textMuted,
            fontSize: 11,
            fontWeight: '700',
            textAlign: 'center',
          }}>
          {t('cook.didntUse')}
        </Text>
      </Pressable>
    </Card>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md },
  inputWrap: { alignItems: 'center', gap: 2 },
  input: {
    width: 72,
    minHeight: 44,
    borderWidth: 1,
    borderRadius: radius.sm,
    textAlign: 'center',
    fontSize: 16,
  },
  skip: {
    width: 56,
    minHeight: 44,
    borderWidth: 1,
    borderRadius: radius.sm,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 4,
  },
});
