import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useAddPantryItems, useUpdateProfile } from '@/data/hooks';
import { useIsAccount, useKitchenItems, useProfileSource } from '@/features/adapters';
import { useAppStore } from '@/store/app-store';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { IngredientPicker } from '@/ui/ingredient-picker';
import { Banner } from '@/ui/kit';
import { OnboardingFrame } from '@/ui/onboarding-frame';
import { space } from '@/ui/theme';

/** Step 4: tap what's in the kitchen. Amounts stay unknown until the user adds them. */
export default function PantryStep() {
  const { t } = useTranslation();
  const account = useIsAccount();
  const { prefs } = useProfileSource();
  const { items } = useKitchenItems();
  const addIngredients = useAppStore((s) => s.addIngredients);
  const completeOnboarding = useAppStore((s) => s.completeOnboarding);
  const addItems = useAddPantryItems();
  const addKey = useActionKey();
  const patchProfile = useUpdateProfile();
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [failed, setFailed] = useState(false);
  const owned = new Set(items.filter((i) => !i.empty).map((i) => i.ingredientId));
  const busy = addItems.isPending || patchProfile.isPending;

  const toggle = (id: string) =>
    setSelected((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const finish = async () => {
    if (account) {
      setFailed(false);
      try {
        if (selected.size > 0) {
          // No quantity: the amount stays unknown (FR-03, D-016).
          const items = [...selected].map((id) => ({ ingredient_id: id }));
          await addItems.mutateAsync({ items, key: addKey.for(signatureOf(items)) });
          addKey.succeeded();
        }
        await patchProfile.mutateAsync({ onboarded: true });
      } catch {
        setFailed(true);
        return;
      }
    } else {
      addIngredients([...selected]);
      completeOnboarding();
    }
    router.dismissAll();
    router.replace('/');
  };

  return (
    <OnboardingFrame
      step={4}
      title={t('onboarding.pantryTitle')}
      body={t('onboarding.pantryBody')}
      actionLabel={
        selected.size > 0
          ? t('onboarding.finishWith', { count: selected.size })
          : t('onboarding.finish')
      }
      actionDisabled={busy}
      onAction={finish}>
      {failed ? (
        <View style={{ marginBottom: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {t('errors.saveFailed')}
          </Banner>
        </View>
      ) : null}
      <IngredientPicker
        selected={selected}
        onToggle={toggle}
        owned={owned}
        defaultCuisines={prefs.cuisines}
      />
    </OnboardingFrame>
  );
}
