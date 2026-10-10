import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Text, View } from 'react-native';

import type { Cuisine } from '@/domain/types';
import { useAppStore } from '@/store/app-store';
import { OnboardingFrame } from '@/ui/onboarding-frame';
import { OptionCard, SectionTitle, Stepper } from '@/ui/primitives';
import { CUISINE_FLAG, space } from '@/ui/theme';

const CUISINES: Cuisine[] = ['indian', 'american', 'canadian'];

/** Step 1: cuisines and household size. */
export default function WelcomeStep() {
  const { t } = useTranslation();
  const { edit } = useLocalSearchParams<{ edit?: string }>();
  const prefs = useAppStore((s) => s.prefs);
  const setPrefs = useAppStore((s) => s.setPrefs);
  const [cuisines, setCuisines] = useState<Cuisine[]>(prefs.cuisines);
  const [household, setHousehold] = useState(prefs.householdSize);

  const toggle = (c: Cuisine) =>
    setCuisines((cur) => (cur.includes(c) ? cur.filter((x) => x !== c) : [...cur, c]));

  const next = () => {
    setPrefs({ cuisines, householdSize: household });
    if (edit) router.back();
    else router.push('/onboarding/diet');
  };

  return (
    <OnboardingFrame
      step={1}
      edit={!!edit}
      title={edit ? t('me.cuisines') : t('onboarding.welcomeTitle')}
      body={edit ? undefined : t('onboarding.welcomeBody')}
      onAction={next}
      actionDisabled={cuisines.length === 0}>
      {!edit ? (
        <Text
          style={{ fontSize: 56, textAlign: 'center', marginVertical: space.md }}
          accessible={false}>
          🍛 🥞 🍁
        </Text>
      ) : null}
      <SectionTitle hint={t('onboarding.cuisinesHint')}>
        {t('onboarding.cuisinesTitle')}
      </SectionTitle>
      <View style={{ gap: space.sm }}>
        {CUISINES.map((c) => (
          <OptionCard
            key={c}
            mode="checkbox"
            emoji={CUISINE_FLAG[c]}
            title={t(`cuisine.${c}`)}
            description={t(`onboarding.cuisineHint.${c}`)}
            selected={cuisines.includes(c)}
            onPress={() => toggle(c)}
          />
        ))}
      </View>
      <SectionTitle>{t('onboarding.householdTitle')}</SectionTitle>
      <Stepper
        label={t('onboarding.householdLabel')}
        value={household}
        onChange={setHousehold}
        min={1}
        max={12}
      />
    </OnboardingFrame>
  );
}
