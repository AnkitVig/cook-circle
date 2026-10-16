import * as AppleAuthentication from 'expo-apple-authentication';
import { Redirect, router } from 'expo-router';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Text, useColorScheme, View } from 'react-native';

import { getMe, updateProfile } from 'api-client';

import { unwrap } from '@/lib/api-error';
import { appleAvailable, googleConfigured, signInWithApple, signInWithGoogle } from '@/lib/auth';
import { accountsAvailable } from '@/lib/env';
import { useSessionStore } from '@/store/session-store';
import { Banner } from '@/ui/kit';
import { Button, Screen, Txt } from '@/ui/primitives';
import { radius, space } from '@/ui/theme';

/** Entry point when no mode has been chosen (D-093): sign in, or carry on as a guest. */
export default function WelcomeScreen() {
  const { t } = useTranslation();
  const scheme = useColorScheme();
  const mode = useSessionStore((s) => s.mode);
  const setMode = useSessionStore((s) => s.setMode);
  const [apple, setApple] = useState(false);
  const [busy, setBusy] = useState<'apple' | 'google' | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    appleAvailable().then(setApple);
  }, []);

  if (mode !== 'undecided') return <Redirect href="/" />;

  const run = async (kind: 'apple' | 'google') => {
    setError(null);
    setBusy(kind);
    try {
      const result = kind === 'apple' ? await signInWithApple() : await signInWithGoogle();
      if (result.ok) {
        // Apple shares the name only on the first sign-in. Fill it in only when the profile
        // has none, so a name the person chose is never overwritten.
        const fullName = result.fullName;
        if (fullName) {
          void unwrap(getMe())
            .then((me) =>
              me.profile.display_name
                ? undefined
                : unwrap(updateProfile({ body: { display_name: fullName } })),
            )
            .catch(() => {});
        }
        setMode('account');
        router.replace('/');
      }
    } catch {
      setError(t('auth.signInFailed'));
    } finally {
      setBusy(null);
    }
  };

  const continueAsGuest = () => {
    setMode('guest');
    router.replace('/');
  };

  return (
    <Screen edges={['top', 'bottom']} contentStyle={{ flexGrow: 1, justifyContent: 'center' }}>
      <View style={{ alignItems: 'center', gap: space.md, marginBottom: space.xxl }}>
        <Text style={{ fontSize: 64 }} accessible={false}>
          🍛
        </Text>
        <Txt variant="display" accessibilityRole="header" style={{ textAlign: 'center' }}>
          {t('auth.welcomeTitle')}
        </Txt>
        <Txt tone="muted" style={{ textAlign: 'center' }}>
          {t('auth.welcomeBody')}
        </Txt>
      </View>

      <View style={{ gap: space.md }}>
        {accountsAvailable && apple ? (
          <AppleAuthentication.AppleAuthenticationButton
            buttonType={AppleAuthentication.AppleAuthenticationButtonType.CONTINUE}
            buttonStyle={
              scheme === 'dark'
                ? AppleAuthentication.AppleAuthenticationButtonStyle.WHITE
                : AppleAuthentication.AppleAuthenticationButtonStyle.BLACK
            }
            cornerRadius={radius.md}
            style={{ height: 52, opacity: busy ? 0.5 : 1 }}
            onPress={() => !busy && run('apple')}
          />
        ) : null}
        {accountsAvailable && googleConfigured ? (
          <Button
            variant="secondary"
            icon="G"
            label={t('auth.continueGoogle')}
            disabled={!!busy}
            onPress={() => run('google')}
          />
        ) : null}
        {accountsAvailable ? (
          <Button
            variant="secondary"
            icon="✉️"
            label={t('auth.continueEmail')}
            disabled={!!busy}
            onPress={() => router.push('/auth/email')}
          />
        ) : null}
        {error ? (
          <Banner tone="caution" icon="⚠️">
            {error}
          </Banner>
        ) : null}
        <Button
          variant="ghost"
          label={t('auth.continueGuest')}
          accessibilityHint={t('auth.guestHint')}
          onPress={continueAsGuest}
        />
        <Txt variant="caption" tone="muted" style={{ textAlign: 'center' }}>
          {accountsAvailable ? t('auth.guestHint') : t('auth.accountsUnavailable')}
        </Txt>
      </View>
    </Screen>
  );
}
