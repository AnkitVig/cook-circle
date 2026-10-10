import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { CATEGORY_ORDER, getIngredient, searchIngredients } from '@/domain/catalog';
import type { PantryItem } from '@/domain/types';
import { useAppStore } from '@/store/app-store';
import { formatQty } from '@/ui/format';
import { Button, EmptyState, Pill, Screen, Txt } from '@/ui/primitives';
import { radius, space, useTheme } from '@/ui/theme';

export default function KitchenScreen() {
  const { t } = useTranslation();
  const theme = useTheme();
  const pantry = useAppStore((s) => s.pantry);
  const [query, setQuery] = useState('');

  const sections = useMemo(() => {
    const matching = new Set(searchIngredients(query).map((i) => i.id));
    const items = pantry.filter((p) => matching.has(p.ingredientId));
    return CATEGORY_ORDER.map((category) => ({
      category,
      items: items
        .filter((p) => getIngredient(p.ingredientId).category === category)
        .sort((a, b) =>
          getIngredient(a.ingredientId).name.localeCompare(getIngredient(b.ingredientId).name),
        ),
    })).filter((s) => s.items.length > 0);
  }, [pantry, query]);

  return (
    <Screen>
      <View style={styles.header}>
        <View style={{ flex: 1 }}>
          <Txt variant="display" accessibilityRole="header">
            {t('kitchen.title')}
          </Txt>
          <Txt tone="muted">{t('kitchen.subtitle', { count: pantry.length })}</Txt>
        </View>
      </View>
      <Button
        icon="➕"
        label={t('kitchen.add')}
        onPress={() => router.push('/pantry/add')}
        style={{ marginVertical: space.lg }}
      />

      {pantry.length === 0 ? (
        <EmptyState emoji="🧺" title={t('kitchen.emptyTitle')} body={t('kitchen.emptyBody')} />
      ) : (
        <>
          <TextInput
            value={query}
            onChangeText={setQuery}
            placeholder={t('kitchen.filterPlaceholder')}
            placeholderTextColor={theme.textMuted}
            accessibilityLabel={t('kitchen.filterPlaceholder')}
            autoCorrect={false}
            autoCapitalize="none"
            clearButtonMode="while-editing"
            style={[
              styles.search,
              { backgroundColor: theme.surface, borderColor: theme.border, color: theme.text },
            ]}
          />
          {sections.map((s) => (
            <View key={s.category} style={{ marginTop: space.xl }}>
              <Txt
                variant="label"
                tone="muted"
                accessibilityRole="header"
                style={{ marginBottom: space.sm }}>
                {t(`category.${s.category}`).toUpperCase()}
              </Txt>
              <View
                style={[
                  styles.group,
                  { backgroundColor: theme.surface, borderColor: theme.border },
                ]}>
                {s.items.map((item, i) => (
                  <PantryRow key={item.id} item={item} last={i === s.items.length - 1} />
                ))}
              </View>
            </View>
          ))}
        </>
      )}
    </Screen>
  );
}

function PantryRow({ item, last }: { item: PantryItem; last: boolean }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const ingredient = getIngredient(item.ingredientId);
  const amount =
    item.quantity === null
      ? t('kitchen.amountUnknown')
      : item.quantity === 0
        ? t('kitchen.usedUp')
        : formatQty(item.quantity, item.unit);

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${ingredient.name}, ${amount}`}
      accessibilityHint={t('kitchen.itemTitle')}
      onPress={() => router.push({ pathname: '/pantry/[id]', params: { id: item.id } })}
      style={({ pressed }) => [
        styles.row,
        !last && { borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: theme.border },
        pressed && { backgroundColor: theme.surfaceAlt },
      ]}>
      <Text style={styles.rowEmoji}>{ingredient.emoji}</Text>
      <Txt variant="label" style={{ flex: 1 }}>
        {ingredient.name}
      </Txt>
      {item.quantity === null ? (
        <Pill tone="caution" label={amount} />
      ) : item.quantity === 0 ? (
        <Pill tone="neutral" label={amount} />
      ) : (
        <Txt tone="muted">{amount}</Txt>
      )}
      <Text style={{ color: theme.textMuted, fontSize: 20 }}>›</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'flex-end' },
  search: {
    minHeight: 48,
    borderRadius: radius.md,
    borderWidth: 1,
    paddingHorizontal: space.lg,
    fontSize: 16,
  },
  group: { borderRadius: radius.lg, borderWidth: 1, overflow: 'hidden' },
  row: {
    minHeight: 56,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.lg,
  },
  rowEmoji: { fontSize: 24, width: 32, textAlign: 'center' },
});
