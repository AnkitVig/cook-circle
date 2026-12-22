import { router, useLocalSearchParams } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { Text, View } from 'react-native';

import { useAccountUserId } from '@/data/hooks';
import { AcceptInvite } from '@/features/accept-invite';
import { accountsAvailable } from '@/lib/env';
import { savePendingInvite } from '@/lib/pending-invite';
import { useSessionStore } from '@/store/session-store';
import { Button, Screen, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * Universal/app link target `https://<domain>/invite/{token}` (E02-T05). Opening the link
 * never joins anything by itself; the person confirms. Signed-out people are asked to sign in.
 */
export default function InviteLinkScreen() {
  const { t } = useTranslation();
  const { token } = useLocalSearchParams<{ token: string }>();
  const userId = useAccountUserId();
  const setMode = useSessionStore((s) => s.setMode);

  return (
    <Screen edges={[]} contentStyle={{ gap: space.lg }}>
      <View style={{ alignItems: 'center', gap: space.sm, marginTop: space.lg }}>
        <Text style={{ fontSize: 56 }} accessible={false}>
          ✉️
        </Text>
        <Txt variant="title" accessibilityRole="header" style={{ textAlign: 'center' }}>
          {t('household.inviteTitle')}
        </Txt>
      </View>
      {userId ? (
        <AcceptInvite token={token} />
      ) : (
        <View style={{ gap: space.md }}>
          <Txt tone="muted">{t('household.signInToJoin')}</Txt>
          {accountsAvailable ? (
            <Button
              label={t('household.signInAction')}
              onPress={async () => {
                // Keep the link through sign-in; it is offered again once signed in (D-159).
                if (token) await savePendingInvite(token).catch(() => {});
                setMode('undecided');
                router.replace('/welcome');
              }}
            />
          ) : null}
        </View>
      )}
    </Screen>
  );
}
