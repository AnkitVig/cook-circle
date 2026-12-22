import type { HouseholdOut } from 'api-client';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Text, View } from 'react-native';

import { useAcceptInvite } from '@/data/hooks';
import { isApiError } from '@/lib/api-error';
import { Banner } from '@/ui/kit';
import { Button, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** Explicit acceptance (FR-02): joining always needs a tap, never happens on link open. */
export function AcceptInvite({ code, token }: { code?: string; token?: string }) {
  const { t } = useTranslation();
  const accept = useAcceptInvite();
  const [joined, setJoined] = useState<HouseholdOut | null>(null);

  if (joined) {
    return (
      <View style={{ alignItems: 'center', gap: space.md }}>
        <Text style={{ fontSize: 56 }} accessible={false}>
          🏡
        </Text>
        <Txt variant="title" accessibilityRole="header" style={{ textAlign: 'center' }}>
          {t('household.joinedTitle', { name: joined.name })}
        </Txt>
        <Txt tone="muted" style={{ textAlign: 'center' }}>
          {t('household.joinedBody')}
        </Txt>
        <Button
          label={t('common.continue')}
          style={{ alignSelf: 'stretch' }}
          onPress={() => {
            router.dismissAll();
            router.replace('/kitchen');
          }}
        />
      </View>
    );
  }

  const error = accept.error;
  const message = error
    ? isApiError(error, 'invite_invalid') || isApiError(error, 404)
      ? t('household.inviteInvalid')
      : isApiError(error, 429)
        ? t('household.tooManyAttempts')
        : t('errors.saveFailed')
    : null;

  return (
    <View style={{ gap: space.md }}>
      <Txt tone="muted">{t('household.joinBody')}</Txt>
      {message ? (
        <Banner tone="caution" icon="⚠️">
          {message}
        </Banner>
      ) : null}
      <Button
        label={accept.isPending ? t('household.joining') : t('household.join')}
        disabled={accept.isPending || (!code && !token)}
        onPress={async () => {
          try {
            setJoined(await accept.mutateAsync({ code, token }));
          } catch {
            // Message above.
          }
        }}
      />
    </View>
  );
}
