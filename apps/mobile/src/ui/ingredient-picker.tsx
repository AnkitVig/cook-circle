import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import type { Cuisine } from '@/domain/types';
import { useIngredientOptions, type PickerItem } from '@/features/adapters';

import { ErrorState, SkeletonList } from './kit';
import { Chip, ChipRow, Txt } from './primitives';
import { CUISINE_FLAG, radius, space, useTheme } from './theme';

const CUISINES: Cuisine[] = ['indian', 'american', 'canadian'];

/**
 * Tap-to-select ingredient grid with typeahead search and cuisine filter.
 * `owned` ingredients are already in the kitchen and shown as such, never added twice.
 * Guest mode searches the device catalog; account mode uses `GET /v1/ingredients`
 * (debounced typeahead with alias matches such as "jeera" → cumin).
 */
export function IngredientPicker({
  selected,
  onToggle,
  owned = new Set<string>(),
  defaultCuisines = [],
}: {
  selected: Set<string>;
  onToggle: (id: string) => void;
  owned?: Set<string>;
  defaultCuisines?: Cuisine[];
}) {
  const t = useTheme();
  const { t: tr } = useTranslation();
  const [query, setQuery] = useState('');
  const [cuisine, setCuisine] = useState<Cuisine | null>(
    defaultCuisines.length === 1 ? defaultCuisines[0] : null,
  );

  const { sections, loading, error, retry } = useIngredientOptions(query, cuisine);

  return (
    <View style={{ gap: space.md }}>
      <TextInput
        value={query}
        onChangeText={setQuery}
        placeholder={tr('picker.searchPlaceholder')}
        placeholderTextColor={t.textMuted}
        accessibilityLabel={tr('picker.searchLabel')}
        autoCorrect={false}
        autoCapitalize="none"
        clearButtonMode="while-editing"
        style={[
          styles.search,
          { backgroundColor: t.surface, borderColor: t.border, color: t.text },
        ]}
      />
      <ChipRow>
        <Chip
          label={tr('cuisine.all')}
          selected={cuisine === null}
          onPress={() => setCuisine(null)}
          mode="radio"
        />
        {CUISINES.map((c) => (
          <Chip
            key={c}
            label={tr(`cuisine.${c}`)}
            emoji={CUISINE_FLAG[c]}
            selected={cuisine === c}
            onPress={() => setCuisine(c)}
            mode="radio"
          />
        ))}
      </ChipRow>

      {loading ? <SkeletonList count={2} height={100} /> : null}
      {error && !loading ? <ErrorState onRetry={retry} /> : null}

      {!loading &&
      !error &&
      (sections.length === 0 || sections.every((s) => s.items.length === 0)) ? (
        <Txt tone="muted" style={{ paddingVertical: space.lg }}>
          {tr('picker.noResults', { query })}
        </Txt>
      ) : null}

      {sections.map((s) => (
        <View key={s.category ?? 'results'} style={{ gap: space.sm }}>
          {s.category ? (
            <View style={{ marginTop: space.sm }}>
              <Txt variant="heading" accessibilityRole="header">
                {tr(`category.${s.category}`)}
              </Txt>
              {s.category === 'staples' || s.category === 'spices' ? (
                <Txt variant="caption" tone="muted">
                  {tr('picker.staplesHint')}
                </Txt>
              ) : null}
            </View>
          ) : null}
          <View style={styles.grid}>
            {s.items.map((i) => (
              <Tile
                key={i.id}
                ingredient={i}
                selected={selected.has(i.id) || owned.has(i.id)}
                owned={owned.has(i.id)}
                onPress={() => onToggle(i.id)}
              />
            ))}
          </View>
        </View>
      ))}
    </View>
  );
}

function Tile({
  ingredient,
  selected,
  owned,
  onPress,
}: {
  ingredient: PickerItem;
  selected: boolean;
  owned: boolean;
  onPress: () => void;
}) {
  const t = useTheme();
  const { t: tr } = useTranslation();
  const alias =
    ingredient.matchedAlias &&
    ingredient.matchedAlias.toLowerCase() !== ingredient.name.toLowerCase()
      ? ingredient.matchedAlias
      : null;
  const label = alias ? `${ingredient.name} (${alias})` : ingredient.name;
  return (
    <Pressable
      accessibilityRole="checkbox"
      accessibilityState={{ checked: selected, disabled: owned }}
      accessibilityLabel={owned ? `${ingredient.name}, ${tr('picker.inKitchen')}` : label}
      disabled={owned}
      onPress={onPress}
      style={({ pressed }) => [
        styles.tile,
        {
          backgroundColor: selected ? t.primarySoft : t.surface,
          borderColor: selected ? t.primary : t.border,
          opacity: owned ? 0.6 : pressed ? 0.8 : 1,
          transform: [{ scale: pressed ? 0.97 : 1 }],
        },
      ]}>
      <Text style={styles.tileEmoji}>{ingredient.emoji}</Text>
      <Text numberOfLines={2} style={[styles.tileLabel, { color: t.text }]}>
        {ingredient.name}
      </Text>
      {alias ? (
        <Text numberOfLines={1} style={[styles.tileOwned, { color: t.textMuted }]}>
          {alias}
        </Text>
      ) : null}
      {owned ? (
        <Text style={[styles.tileOwned, { color: t.textMuted }]}>{tr('picker.inKitchen')}</Text>
      ) : selected ? (
        <View style={[styles.badge, { backgroundColor: t.primary }]}>
          <Text style={[styles.badgeText, { color: t.onPrimary }]}>✓</Text>
        </View>
      ) : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  search: {
    minHeight: 48,
    borderRadius: radius.md,
    borderWidth: 1,
    paddingHorizontal: space.lg,
    fontSize: 16,
  },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  tile: {
    width: '31.5%',
    minHeight: 96,
    borderRadius: radius.md,
    borderWidth: 1.5,
    alignItems: 'center',
    justifyContent: 'center',
    padding: space.sm,
    gap: 4,
  },
  tileEmoji: { fontSize: 30 },
  tileLabel: { fontSize: 13, fontWeight: '600', textAlign: 'center' },
  tileOwned: { fontSize: 11, fontWeight: '600' },
  badge: {
    position: 'absolute',
    top: 6,
    right: 6,
    width: 20,
    height: 20,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
  },
  badgeText: { fontSize: 12, fontWeight: '800' },
});
