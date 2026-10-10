import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useAppStore } from '@/store/app-store';
import { IngredientPicker } from '@/ui/ingredient-picker';
import { Button, Screen } from '@/ui/primitives';
import { space } from '@/ui/theme';

export default function AddGroceriesScreen() {
  const { t } = useTranslation();
  const pantry = useAppStore((s) => s.pantry);
  const cuisines = useAppStore((s) => s.prefs.cuisines);
  const addIngredients = useAppStore((s) => s.addIngredients);
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const owned = new Set(pantry.map((p) => p.ingredientId));

  const toggle = (id: string) =>
    setSelected((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <Screen
      edges={[]}
      footer={
        <View style={{ paddingBottom: space.sm }}>
          <Button
            label={t('kitchen.addButton', { count: selected.size })}
            disabled={selected.size === 0}
            onPress={() => {
              addIngredients([...selected]);
              router.back();
            }}
          />
        </View>
      }>
      <IngredientPicker
        selected={selected}
        onToggle={toggle}
        owned={owned}
        defaultCuisines={cuisines}
      />
    </Screen>
  );
}
