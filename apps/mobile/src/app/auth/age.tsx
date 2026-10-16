import { getCalendars } from 'expo-localization';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useAttestAge, useMe, useUpdateProfile } from '@/data/hooks';
import { signOutEverywhere } from '@/data/providers';
import { isApiError } from '@/lib/api-error';
import { getInstallId } from '@/lib/install-id';
import { Banner } from '@/ui/kit';
import { Button, Chip, ChipRow, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

const THIS_YEAR = new Date().getFullYear();
const DECADES = Array.from({ length: 11 }, (_, i) => Math.floor(THIS_YEAR / 10) * 10 - i * 10);

/**
 * Neutral age screen (A01, T38): birth year only, nothing pre-selected, no hint about the
 * cut-off. The year is sent once and the server stores only that an adult attested.
 */
export default function AgeScreen() {
  const { t } = useTranslation();
  const attest = useAttestAge();
  const me = useMe();
  const patchProfile = useUpdateProfile();
  const [decade, setDecade] = useState<number | null>(null);
  const [year, setYear] = useState<number | null>(null);

  const submit = async () => {
    if (year === null) return;
    try {
      await attest.mutateAsync({ birthYear: year, installId: await getInstallId() });
      // New accounts start in UTC; the diary day needs the person's own zone (§16).
      const deviceTz = getCalendars()[0]?.timeZone;
      if (deviceTz && me.data?.profile.time_zone === 'UTC' && deviceTz !== 'UTC') {
        await patchProfile.mutateAsync({ time_zone: deviceTz }).catch(() => {});
      }
      router.replace('/');
    } catch (e) {
      if (isApiError(e, 'under_age') || isApiError(e, 'age_gate_locked')) {
        router.replace('/auth/blocked');
      }
    }
  };

  const years =
    decade === null
      ? []
      : Array.from({ length: 10 }, (_, i) => decade + i).filter((y) => y <= THIS_YEAR);

  return (
    <Screen
      edges={['top']}
      footer={
        <View style={{ paddingBottom: space.sm, gap: space.sm }}>
          <Button
            label={t('common.continue')}
            onPress={submit}
            disabled={year === null || attest.isPending}
          />
          <Button variant="ghost" label={t('settings.signOut')} onPress={signOutEverywhere} />
        </View>
      }>
      <Txt variant="title" accessibilityRole="header" style={{ marginTop: space.xl }}>
        {t('auth.ageTitle')}
      </Txt>
      <Txt tone="muted" style={{ marginTop: space.sm }}>
        {t('auth.ageBody')}
      </Txt>

      <SectionTitle>{t('auth.ageDecade')}</SectionTitle>
      <View accessibilityRole="radiogroup">
        <ChipRow>
          {DECADES.map((d) => (
            <Chip
              key={d}
              mode="radio"
              label={t('auth.decade', { decade: d })}
              selected={decade === d}
              onPress={() => {
                setDecade(d);
                setYear(null);
              }}
            />
          ))}
        </ChipRow>
      </View>

      {decade !== null ? (
        <>
          <SectionTitle>{t('auth.ageYear')}</SectionTitle>
          <View accessibilityRole="radiogroup">
            <ChipRow>
              {years.map((y) => (
                <Chip
                  key={y}
                  mode="radio"
                  label={String(y)}
                  selected={year === y}
                  onPress={() => setYear(y)}
                />
              ))}
            </ChipRow>
          </View>
        </>
      ) : null}

      {attest.isError && !isApiError(attest.error, 'under_age') ? (
        <View style={{ marginTop: space.lg }}>
          <Banner tone="caution" icon="⚠️">
            {t('errors.body')}
          </Banner>
        </View>
      ) : null}
    </Screen>
  );
}
