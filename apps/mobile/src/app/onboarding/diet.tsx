import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import type { Allergen, DietPattern, Exclusion, SpiceLevel } from '@/domain/types';
import { useProfileSource } from '@/features/adapters';
import { Banner } from '@/ui/kit';
import { OnboardingFrame } from '@/ui/onboarding-frame';
import { Chip, ChipRow, OptionCard, SectionTitle, Segmented } from '@/ui/primitives';
import { space } from '@/ui/theme';

const DIETS: { id: DietPattern; emoji: string }[] = [
  { id: 'none', emoji: '🍽️' },
  { id: 'vegetarian', emoji: '🥗' },
  { id: 'eggetarian', emoji: '🥚' },
  { id: 'vegan', emoji: '🌱' },
  { id: 'jain', emoji: '🪷' },
  { id: 'pescatarian', emoji: '🐟' },
];

const EXCLUSIONS: { id: Exclusion; emoji: string }[] = [
  { id: 'no_beef', emoji: '🐄' },
  { id: 'no_pork', emoji: '🐖' },
  { id: 'halal', emoji: '☪️' },
];

const ALLERGENS: { id: Allergen; emoji: string }[] = [
  { id: 'peanut', emoji: '🥜' },
  { id: 'tree_nut', emoji: '🌰' },
  { id: 'milk', emoji: '🥛' },
  { id: 'egg', emoji: '🥚' },
  { id: 'wheat', emoji: '🌾' },
  { id: 'soy', emoji: '🫘' },
  { id: 'fish', emoji: '🐟' },
  { id: 'shellfish', emoji: '🦐' },
  { id: 'sesame', emoji: '⚪' },
  { id: 'mustard', emoji: '🟡' },
];

function toggled<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((x) => x !== value) : [...list, value];
}

/** Step 2: diet pattern, exclusions, allergies and spice level. */
export default function DietStep() {
  const { t } = useTranslation();
  const { edit } = useLocalSearchParams<{ edit?: string }>();
  const source = useProfileSource();
  const prefs = source.prefs;
  const [failed, setFailed] = useState(false);
  const [diet, setDiet] = useState(prefs.diet);
  const [exclusions, setExclusions] = useState(prefs.exclusions);
  const [allergens, setAllergens] = useState(prefs.allergens);
  const [spice, setSpice] = useState<SpiceLevel>(prefs.spice);

  const next = async () => {
    setFailed(false);
    try {
      await source.savePrefs({ diet, exclusions, allergens, spice });
    } catch {
      setFailed(true);
      return;
    }
    if (edit) router.back();
    else router.push('/onboarding/targets');
  };

  return (
    <OnboardingFrame
      step={2}
      edit={!!edit}
      title={t('onboarding.dietTitle')}
      body={t('onboarding.dietBody')}
      onAction={next}
      actionDisabled={source.saving}>
      <SectionTitle>{t('onboarding.dietPattern')}</SectionTitle>
      <View style={{ gap: space.sm }} accessibilityRole="radiogroup">
        {DIETS.map((d) => (
          <OptionCard
            key={d.id}
            emoji={d.emoji}
            title={t(`diet.${d.id}`)}
            description={t(`diet.${d.id}_desc`)}
            selected={diet === d.id}
            onPress={() => setDiet(d.id)}
          />
        ))}
      </View>

      <SectionTitle>{t('onboarding.exclusionsTitle')}</SectionTitle>
      <ChipRow>
        {EXCLUSIONS.map((e) => (
          <Chip
            key={e.id}
            emoji={e.emoji}
            label={t(`exclusion.${e.id}`)}
            selected={exclusions.includes(e.id)}
            onPress={() => setExclusions((cur) => toggled(cur, e.id))}
          />
        ))}
      </ChipRow>

      <SectionTitle hint={t('onboarding.allergensHint')}>
        {t('onboarding.allergensTitle')}
      </SectionTitle>
      <ChipRow>
        {ALLERGENS.map((a) => (
          <Chip
            key={a.id}
            emoji={a.emoji}
            label={t(`allergen.${a.id}`)}
            selected={allergens.includes(a.id)}
            onPress={() => setAllergens((cur) => toggled(cur, a.id))}
          />
        ))}
      </ChipRow>

      <SectionTitle>{t('onboarding.spiceTitle')}</SectionTitle>
      <Segmented
        value={String(spice)}
        onChange={(v) => setSpice(Number(v) as SpiceLevel)}
        options={[
          { value: '0', label: t('spice.0') },
          { value: '1', label: `🌶️ ${t('spice.1')}` },
          { value: '2', label: `🌶️🌶️ ${t('spice.2')}` },
        ]}
      />
      {failed ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {t('errors.saveFailed')}
          </Banner>
        </View>
      ) : null}
    </OnboardingFrame>
  );
}
