import { useTranslation } from 'react-i18next';
import { Text, View } from 'react-native';

import { signOutEverywhere } from '@/data/providers';
import { Button, Screen, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** Shown after an under-18 attestation. Respectful, no retry loop (the server locks for 24 h). */
export default function BlockedScreen() {
  const { t } = useTranslation();
  return (
    <Screen edges={['top', 'bottom']} contentStyle={{ flexGrow: 1, justifyContent: 'center' }}>
      <View style={{ alignItems: 'center', gap: space.md }}>
        <Text style={{ fontSize: 56 }} accessible={false}>
          🌱
        </Text>
        <Txt variant="title" accessibilityRole="header" style={{ textAlign: 'center' }}>
          {t('auth.blockedTitle')}
        </Txt>
        <Txt tone="muted" style={{ textAlign: 'center' }}>
          {t('auth.blockedBody')}
        </Txt>
        <Button
          label={t('settings.signOut')}
          onPress={signOutEverywhere}
          style={{ alignSelf: 'stretch', marginTop: space.lg }}
        />
      </View>
    </Screen>
  );
}
