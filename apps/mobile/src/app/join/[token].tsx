import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { useAccountUserId } from '@/data/hooks';
import { useRedeemInvite } from '@/data/social-circle';
import { isApiError } from '@/lib/api-error';
import { useActionKey } from '@/lib/use-action-key';
import { Banner } from '@/ui/kit';
import { Button, EmptyState, Screen } from '@/ui/primitives';

/**
 * Opened from a circle or gathering invite link (spec 020 FR-008/FR-014a). Nothing happens until
 * the person taps Join. Link guests of a gathering wait for the host to approve them.
 */
export default function JoinScreen() {
  const { t } = useTranslation();
  const { token } = useLocalSearchParams<{ token: string }>();
  const userId = useAccountUserId();
  const redeem = useRedeemInvite();
  const key = useActionKey();
  const [error, setError] = useState<string | null>(null);

  if (!userId) {
    return (
      <Screen edges={[]}>
        <EmptyState emoji="🔑" title={t('join.signInTitle')} body={t('join.signInBody')}>
          <Button label={t('join.signIn')} onPress={() => router.replace('/welcome')} />
        </EmptyState>
      </Screen>
    );
  }

  const join = async () => {
    setError(null);
    try {
      const out = await redeem.mutateAsync({ token, key: key.for(`redeem:${token}`) });
      key.succeeded();
      if (out.target_kind === 'circle') {
        router.replace({ pathname: '/circles/[id]', params: { id: out.target_id } });
      } else {
        router.replace({ pathname: '/gatherings/[id]', params: { id: out.target_id } });
      }
    } catch (e) {
      setError(
        isApiError(e, 'invite_invalid')
          ? t('join.invalid')
          : isApiError(e, 'circle_full')
            ? t('circles.full')
            : isApiError(e, 'feature_disabled')
              ? t('join.unavailable')
              : t('errors.saveFailed'),
      );
    }
  };

  return (
    <Screen edges={[]}>
      <EmptyState emoji="🫶" title={t('join.title')} body={t('join.body')}>
        {error ? (
          <Banner tone="caution" icon="⚠️">
            {error}
          </Banner>
        ) : null}
        <Button label={t('join.action')} disabled={redeem.isPending} onPress={join} />
        <Button variant="ghost" label={t('join.notNow')} onPress={() => router.replace('/')} />
      </EmptyState>
    </Screen>
  );
}
