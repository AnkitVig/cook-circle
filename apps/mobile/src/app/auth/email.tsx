import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { isValidEmail, sendEmailCode } from '@/lib/auth';
import { emailHandoff } from '@/store/session-store';
import { Banner, TextField } from '@/ui/kit';
import { Button, Screen, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** Email sign-in, step 1: we send a 6-digit code (D-020). No passwords. */
export default function EmailScreen() {
  const { t } = useTranslation();
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const valid = isValidEmail(email);

  const send = async () => {
    if (!valid) {
      setError(t('auth.error_invalid_email'));
      return;
    }
    setBusy(true);
    setError(null);
    const err = await sendEmailCode(email).catch(() => 'unknown' as const);
    setBusy(false);
    if (err) {
      setError(t(`auth.error_${err}`));
      return;
    }
    emailHandoff.set(email.trim());
    router.push('/auth/code');
  };

  return (
    <Screen
      edges={[]}
      footer={
        <View style={{ paddingBottom: space.sm }}>
          <Button
            label={busy ? t('auth.sending') : t('auth.sendCode')}
            onPress={send}
            disabled={busy || !email}
          />
        </View>
      }>
      <Txt variant="title" accessibilityRole="header">
        {t('auth.emailTitle')}
      </Txt>
      <Txt tone="muted" style={{ marginTop: space.sm, marginBottom: space.xl }}>
        {t('auth.emailBody')}
      </Txt>
      <TextField
        label={t('auth.emailLabel')}
        value={email}
        onChangeText={(v) => {
          setEmail(v);
          setError(null);
        }}
        autoCapitalize="none"
        autoCorrect={false}
        autoComplete="email"
        textContentType="emailAddress"
        keyboardType="email-address"
        returnKeyType="send"
        onSubmitEditing={send}
        autoFocus
      />
      {error ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {error}
          </Banner>
        </View>
      ) : null}
    </Screen>
  );
}
