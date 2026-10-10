import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { useAppStore } from '@/store/app-store';
import { IngredientPicker } from '@/ui/ingredient-picker';
import { OnboardingFrame } from '@/ui/onboarding-frame';

/** Step 4: tap what's in the kitchen. Amounts stay unknown until the user adds them. */
export default function PantryStep() {
  const { t } = useTranslation();
  const cuisines = useAppStore((s) => s.prefs.cuisines);
  const pantry = useAppStore((s) => s.pantry);
  const addIngredients = useAppStore((s) => s.addIngredients);
  const completeOnboarding = useAppStore((s) => s.completeOnboarding);
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const owned = new Set(pantry.map((p) => p.ingredientId));

  const toggle = (id: string) =>
    setSelected((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const finish = () => {
    addIngredients([...selected]);
    completeOnboarding();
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
      onAction={finish}>
      <IngredientPicker
        selected={selected}
        onToggle={toggle}
        owned={owned}
        defaultCuisines={cuisines}
      />
    </OnboardingFrame>
  );
}
