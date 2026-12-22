import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useIngredientSearch } from '@/data/hooks';
import { useDebounced } from '@/lib/use-debounced';
import { SkeletonList, TextField } from '@/ui/kit';
import { OptionCard, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

export type PickedIngredient = { id: string; name: string };

/** Typeahead over `GET /v1/ingredients` that picks exactly one catalog ingredient. */
export function IngredientSearchField({
  initialQuery = '',
  selected,
  onSelect,
}: {
  initialQuery?: string;
  selected: PickedIngredient | null;
  onSelect: (i: PickedIngredient) => void;
}) {
  const { t } = useTranslation();
  const [q, setQ] = useState(initialQuery);
  const query = useDebounced(q.trim(), 250);
  const results = useIngredientSearch(query, null, query.length > 0);
  const items = (results.data ?? []).slice(0, 6);

  return (
    <View style={{ gap: space.sm }}>
      <TextField
        label={t('picker.searchLabel')}
        value={q}
        onChangeText={setQ}
        placeholder={t('picker.searchPlaceholder')}
        autoCapitalize="none"
        autoCorrect={false}
      />
      {query && results.isPending ? <SkeletonList count={1} height={70} /> : null}
      {query && results.data?.length === 0 ? (
        <Txt tone="muted">{t('picker.noResults', { query })}</Txt>
      ) : null}
      <View accessibilityRole="radiogroup" style={{ gap: space.sm }}>
        {items.map((i) => (
          <OptionCard
            key={i.id}
            emoji={i.emoji ?? '🥫'}
            title={i.name}
            description={
              i.matched_alias && i.matched_alias.toLowerCase() !== i.name.toLowerCase()
                ? i.matched_alias
                : undefined
            }
            selected={selected?.id === i.id}
            onPress={() => onSelect({ id: i.id, name: i.name })}
          />
        ))}
      </View>
    </View>
  );
}
