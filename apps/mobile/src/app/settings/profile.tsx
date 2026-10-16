import { router } from 'expo-router';
import { getCalendars } from 'expo-localization';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useMe, useUpdateProfile } from '@/data/hooks';
import { Banner, SkeletonList, TextField } from '@/ui/kit';
import { Button, Screen, SectionTitle, Segmented, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** Profile (E07-T01): name, time zone (decides the diary day, §16) and units. */
export default function ProfileScreen() {
  const me = useMe();
  if (!me.data) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={1} />
      </Screen>
    );
  }
  return <ProfileForm profile={me.data.profile} />;
}

function ProfileForm({
  profile,
}: {
  profile: { display_name: string | null; time_zone: string; unit_system: string };
}) {
  const { t } = useTranslation();
  const update = useUpdateProfile();
  const [name, setName] = useState(profile.display_name ?? '');
  const [tz, setTz] = useState(profile.time_zone);
  const [units, setUnits] = useState<'metric' | 'us'>(
    profile.unit_system === 'us' ? 'us' : 'metric',
  );
  const deviceTz = getCalendars()[0]?.timeZone ?? null;

  const save = async () => {
    try {
      await update.mutateAsync({
        display_name: name.trim() || null,
        time_zone: tz.trim() || null,
        unit_system: units,
      });
      router.back();
    } catch {
      // Banner below.
    }
  };

  return (
    <Screen edges={[]} contentStyle={{ gap: space.md }}>
      <TextField
        label={t('settings.displayName')}
        hint={t('settings.displayNameHint')}
        value={name}
        onChangeText={setName}
        maxLength={60}
      />
      <TextField
        label={t('settings.timeZone')}
        hint={t('settings.timeZoneHint')}
        value={tz}
        onChangeText={setTz}
        autoCapitalize="none"
        autoCorrect={false}
      />
      {deviceTz && deviceTz !== tz ? (
        <Button
          variant="ghost"
          label={t('settings.useDeviceTz', { tz: deviceTz })}
          onPress={() => setTz(deviceTz)}
        />
      ) : null}
      <SectionTitle>{t('settings.units')}</SectionTitle>
      <Segmented<'metric' | 'us'>
        value={units}
        onChange={setUnits}
        options={[
          { value: 'metric', label: t('settings.units_metric') },
          { value: 'us', label: t('settings.units_us') },
        ]}
      />
      <Txt variant="caption" tone="muted">
        {t('settings.unitsHint')}
      </Txt>
      {update.isError ? (
        <Banner tone="caution" icon="⚠️">
          {t('errors.saveFailed')}
        </Banner>
      ) : null}
      <View style={{ marginTop: space.lg }}>
        <Button label={t('common.save')} onPress={save} disabled={update.isPending} />
      </View>
    </Screen>
  );
}
