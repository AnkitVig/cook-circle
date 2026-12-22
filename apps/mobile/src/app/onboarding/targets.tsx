import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import {
  gramsForSplit,
  KCAL_RANGE,
  kcalFromMacros,
  validateTargets,
  type MacroSplit,
} from '@/domain/macros';
import type { TargetMode } from '@/domain/types';
import { useProfileSource } from '@/features/adapters';
import { Banner } from '@/ui/kit';
import { OnboardingFrame } from '@/ui/onboarding-frame';
import { Card, Chip, ChipRow, OptionCard, SectionTitle, Stepper, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

const MODES: { id: TargetMode; emoji: string; title: string; desc: string }[] = [
  { id: 'none', emoji: '🍳', title: 'onboarding.targetNone', desc: 'onboarding.targetNoneDesc' },
  {
    id: 'more_protein',
    emoji: '💪',
    title: 'onboarding.targetProtein',
    desc: 'onboarding.targetProteinDesc',
  },
  {
    id: 'custom',
    emoji: '🎯',
    title: 'onboarding.targetCustom',
    desc: 'onboarding.targetCustomDesc',
  },
];

const SPLITS: MacroSplit[] = ['balanced', 'higher_protein', 'lower_carb'];
/** Common label reference value; the user adjusts it. The app never proposes extreme targets. */
const DEFAULT_KCAL = 2000;

/** Step 3: optional calorie and macro targets (FR-04). */
export default function TargetsStep() {
  const { t } = useTranslation();
  const { edit } = useLocalSearchParams<{ edit?: string }>();
  const source = useProfileSource();
  const current = source.targets;
  const [failed, setFailed] = useState(false);

  const [mode, setMode] = useState<TargetMode>(current.mode);
  const [kcal, setKcal] = useState(current.kcal ?? DEFAULT_KCAL);
  const initial = gramsForSplit(current.kcal ?? DEFAULT_KCAL, 'balanced');
  const [split, setSplit] = useState<MacroSplit | null>(current.kcal ? null : 'balanced');
  const [protein, setProtein] = useState(current.proteinG ?? initial.proteinG);
  const [carbs, setCarbs] = useState(current.carbsG ?? initial.carbsG);
  const [fat, setFat] = useState(current.fatG ?? initial.fatG);

  const applySplit = (s: MacroSplit, k = kcal) => {
    const g = gramsForSplit(k, s);
    setSplit(s);
    setProtein(g.proteinG);
    setCarbs(g.carbsG);
    setFat(g.fatG);
  };

  const custom = mode === 'custom';
  const values = custom
    ? { mode, kcal, proteinG: protein, carbsG: carbs, fatG: fat }
    : { mode, kcal: null, proteinG: null, carbsG: null, fatG: null };
  const errors = validateTargets(values);

  const next = async () => {
    setFailed(false);
    try {
      await source.saveTargets(values);
    } catch {
      setFailed(true);
      return;
    }
    if (edit) router.back();
    else router.push('/onboarding/pantry');
  };

  return (
    <OnboardingFrame
      step={3}
      edit={!!edit}
      title={t('onboarding.targetsTitle')}
      body={t('onboarding.targetsBody')}
      onAction={next}
      actionDisabled={errors.length > 0 || source.saving}>
      <View style={{ gap: space.sm }} accessibilityRole="radiogroup">
        {MODES.map((m) => (
          <OptionCard
            key={m.id}
            emoji={m.emoji}
            title={t(m.title)}
            description={t(m.desc)}
            selected={mode === m.id}
            onPress={() => setMode(m.id)}
          />
        ))}
      </View>

      {custom ? (
        <View style={{ gap: space.sm }}>
          <SectionTitle>{t('onboarding.kcalLabel')}</SectionTitle>
          <Stepper
            label={t('onboarding.kcalLabel')}
            value={kcal}
            onChange={(v) => {
              setKcal(v);
              if (split) applySplit(split, v);
            }}
            step={KCAL_RANGE.step}
            min={KCAL_RANGE.min}
            max={KCAL_RANGE.max}
            suffix="kcal"
          />
          <SectionTitle>{t('onboarding.splitTitle')}</SectionTitle>
          <ChipRow>
            {SPLITS.map((s) => (
              <Chip
                key={s}
                mode="radio"
                label={t(`onboarding.split_${s}`)}
                selected={split === s}
                onPress={() => applySplit(s)}
              />
            ))}
          </ChipRow>
          <View style={{ gap: space.sm, marginTop: space.md }}>
            <Stepper
              label={t('onboarding.proteinLabel')}
              value={protein}
              onChange={(v) => {
                setSplit(null);
                setProtein(v);
              }}
              step={5}
              max={400}
              suffix="g"
            />
            <Stepper
              label={t('onboarding.carbsLabel')}
              value={carbs}
              onChange={(v) => {
                setSplit(null);
                setCarbs(v);
              }}
              step={5}
              max={800}
              suffix="g"
            />
            <Stepper
              label={t('onboarding.fatLabel')}
              value={fat}
              onChange={(v) => {
                setSplit(null);
                setFat(v);
              }}
              step={5}
              max={300}
              suffix="g"
            />
          </View>
          <Card style={{ marginTop: space.sm }}>
            <Txt variant="caption" tone="muted">
              {t('onboarding.macroMath', { kcal: kcalFromMacros(protein, carbs, fat) })}
            </Txt>
          </Card>
          {errors.map((e) => (
            <Txt key={e} variant="caption" tone="caution">
              {t(`onboarding.targetError_${e}`, { min: KCAL_RANGE.min, max: KCAL_RANGE.max })}
            </Txt>
          ))}
        </View>
      ) : null}

      <Txt variant="caption" tone="muted" style={{ marginTop: space.xl }}>
        {t('onboarding.targetsNote')}
      </Txt>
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
