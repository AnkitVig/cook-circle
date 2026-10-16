import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useAccountUserId, useUpdateConsents } from '@/data/hooks';
import { CONSENTS_OFF, ConsentForm, type ConsentChoices } from '@/features/consent-form';
import { useSessionStore } from '@/store/session-store';
import { Banner } from '@/ui/kit';
import { Button, Screen, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** Data choices after sign-up (E07-T02). Everything optional is off until switched on. */
export default function ConsentScreen() {
  const { t } = useTranslation();
  const userId = useAccountUserId();
  const markReviewed = useSessionStore((s) => s.markConsentReviewed);
  const update = useUpdateConsents();
  const [value, setValue] = useState<ConsentChoices>(CONSENTS_OFF);

  const save = async () => {
    try {
      await update.mutateAsync({ ...value });
      if (userId) markReviewed(userId);
      router.replace('/');
    } catch {
      // Error banner below; nothing is assumed consented on failure.
    }
  };

  return (
    <Screen
      edges={['top']}
      footer={
        <View style={{ paddingBottom: space.sm }}>
          <Button label={t('consent.save')} onPress={save} disabled={update.isPending} />
        </View>
      }>
      <Txt variant="title" accessibilityRole="header" style={{ marginTop: space.xl }}>
        {t('consent.title')}
      </Txt>
      <Txt tone="muted" style={{ marginTop: space.sm, marginBottom: space.lg }}>
        {t('consent.body')}
      </Txt>
      <ConsentForm value={value} onChange={setValue} disabled={update.isPending} />
      <Txt variant="caption" tone="muted" style={{ marginTop: space.lg }}>
        {t('consent.footer')}
      </Txt>
      {update.isError ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {t('errors.body')}
          </Banner>
        </View>
      ) : null}
    </Screen>
  );
}
