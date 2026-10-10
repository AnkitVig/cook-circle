import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, StyleSheet, Switch, Text, TextInput, View } from 'react-native';

import { getIngredient } from '@/domain/catalog';
import type { Unit } from '@/domain/types';
import { useAppStore } from '@/store/app-store';
import { parseAmount } from '@/ui/format';
import { Button, Chip, ChipRow, Screen, Txt } from '@/ui/primitives';
import { radius, space, useTheme } from '@/ui/theme';

const UNITS: Unit[] = ['g', 'ml', 'pcs', 'tbsp', 'tsp'];

export default function PantryItemScreen() {
  const { t } = useTranslation();
  const theme = useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const item = useAppStore((s) => s.pantry.find((p) => p.id === id));
  const updatePantryItem = useAppStore((s) => s.updatePantryItem);
  const removePantryItem = useAppStore((s) => s.removePantryItem);

  const [known, setKnown] = useState(item?.quantity !== null && item?.quantity !== undefined);
  const [text, setText] = useState(item?.quantity != null ? String(item.quantity) : '');
  const [unit, setUnit] = useState<Unit>(item?.unit ?? 'g');

  if (!item) return null;
  const ingredient = getIngredient(item.ingredientId);
  const amount = parseAmount(text);
  const invalid = known && amount === null;

  const save = () => {
    updatePantryItem(item.id, { quantity: known ? amount : null, unit });
    router.back();
  };

  const remove = () =>
    Alert.alert(t('kitchen.removeConfirm', { name: ingredient.name }), undefined, [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('common.remove'),
        style: 'destructive',
        onPress: () => {
          router.back();
          removePantryItem(item.id);
        },
      },
    ]);

  return (
    <Screen edges={[]} contentStyle={{ gap: space.lg }}>
      <View style={styles.head}>
        <Text style={{ fontSize: 44 }}>{ingredient.emoji}</Text>
        <Txt variant="title" style={{ flex: 1 }}>
          {ingredient.name}
        </Txt>
      </View>

      <View
        style={[styles.switchRow, { backgroundColor: theme.surface, borderColor: theme.border }]}>
        <Txt variant="label" style={{ flex: 1 }}>
          {t('kitchen.knowAmount')}
        </Txt>
        <Switch
          value={known}
          onValueChange={setKnown}
          accessibilityLabel={t('kitchen.knowAmount')}
          trackColor={{ true: theme.primary, false: theme.border }}
        />
      </View>

      {known ? (
        <View style={{ gap: space.md }}>
          <TextInput
            value={text}
            onChangeText={setText}
            keyboardType="decimal-pad"
            placeholder="0"
            placeholderTextColor={theme.textMuted}
            accessibilityLabel={t('kitchen.amountLabel')}
            autoFocus={!text}
            style={[
              styles.amount,
              {
                backgroundColor: theme.surface,
                borderColor: invalid ? theme.caution : theme.border,
                color: theme.text,
              },
            ]}
          />
          {invalid ? (
            <Txt variant="caption" tone="caution">
              {t('kitchen.invalidAmount')}
            </Txt>
          ) : null}
          <Txt variant="label" tone="muted">
            {t('kitchen.unitLabel')}
          </Txt>
          <ChipRow>
            {UNITS.map((u) => (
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
      ) : (
        <Txt tone="muted">{t('kitchen.unknownHint')}</Txt>
      )}

      <Button label={t('common.save')} onPress={save} disabled={invalid} />
      <Button variant="danger" label={t('common.remove')} onPress={remove} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  switchRow: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: 56,
    paddingHorizontal: space.lg,
    borderRadius: radius.md,
    borderWidth: 1,
  },
  amount: {
    minHeight: 56,
    borderRadius: radius.md,
    borderWidth: 1,
    paddingHorizontal: space.lg,
    fontSize: 24,
    fontWeight: '600',
  },
});
