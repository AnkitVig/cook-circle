import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useAddPantryItems } from '@/data/hooks';
import { useIsAccount, useKitchenItems, useProfileSource } from '@/features/adapters';
import { useAppStore } from '@/store/app-store';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { IngredientPicker } from '@/ui/ingredient-picker';
import { Banner } from '@/ui/kit';
import { Button, Screen } from '@/ui/primitives';
import { space } from '@/ui/theme';

export default function AddGroceriesScreen() {
  const { t } = useTranslation();
  const account = useIsAccount();
  const { items } = useKitchenItems();
  const { prefs } = useProfileSource();
  const addIngredients = useAppStore((s) => s.addIngredients);
  const addItems = useAddPantryItems();
  const addKey = useActionKey();
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const owned = new Set(items.filter((i) => !i.empty).map((i) => i.ingredientId));

  const toggle = (id: string) =>
    setSelected((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const add = async () => {
    if (account) {
      try {
        // Repeated taps never duplicate a lot (D-110); amounts stay unknown until added.
        const items = [...selected].map((id) => ({ ingredient_id: id }));
        await addItems.mutateAsync({ items, key: addKey.for(signatureOf(items)) });
        addKey.succeeded();
      } catch {
        return;
      }
    } else {
      addIngredients([...selected]);
    }
    router.back();
  };

  return (
    <Screen
      edges={[]}
      footer={
        <View style={{ paddingBottom: space.sm, gap: space.sm }}>
          {addItems.isError ? (
            <Banner tone="caution" icon="⚠️">
              {t('errors.saveFailed')}
            </Banner>
          ) : null}
          <Button
            label={t('kitchen.addButton', { count: selected.size })}
            disabled={selected.size === 0 || addItems.isPending}
            onPress={add}
          />
        </View>
      }>
      <IngredientPicker
        selected={selected}
        onToggle={toggle}
        owned={owned}
        defaultCuisines={prefs.cuisines}
      />
    </Screen>
  );
}
