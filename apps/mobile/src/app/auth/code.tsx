import { Redirect, router } from 'expo-router';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { sendEmailCode, verifyEmailCode } from '@/lib/auth';
import { emailHandoff, useSessionStore } from '@/store/session-store';
import { Banner, TextField } from '@/ui/kit';
import { Button, Screen, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

const RESEND_SECONDS = 60;

/** Email sign-in, step 2: enter the 6-digit code, with a resend cooldown. */
export default function CodeScreen() {
  const { t } = useTranslation();
  const [email] = useState(() => emailHandoff.get() ?? '');
  const setMode = useSessionStore((s) => s.setMode);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [cooldown, setCooldown] = useState(RESEND_SECONDS);

  useEffect(() => {
    if (cooldown <= 0) return;
    const id = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(id);
  }, [cooldown]);

  const digits = code.replace(/\D/g, '');
  const complete = digits.length === 6;

  const verify = async (value = digits) => {
    if (value.length !== 6 || busy) return;
    setBusy(true);
    setError(null);
    const err = await verifyEmailCode(email, value).catch(() => 'unknown' as const);
    setBusy(false);
    if (err) {
      setError(t(`auth.error_${err}`));
      return;
    }
    emailHandoff.clear();
    setMode('account');
    router.dismissAll();
    router.replace('/');
  };

  const resend = async () => {
    setError(null);
    setInfo(null);
    const err = await sendEmailCode(email).catch(() => 'unknown' as const);
    if (err) setError(t(`auth.error_${err}`));
    else {
      setInfo(t('auth.codeResent'));
      setCooldown(RESEND_SECONDS);
    }
  };

  if (!email) return <Redirect href="/auth/email" />;

  return (
    <Screen
      edges={[]}
      footer={
        <View style={{ paddingBottom: space.sm, gap: space.sm }}>
          <Button
            label={busy ? t('auth.verifying') : t('auth.verify')}
            onPress={() => verify()}
            disabled={!complete || busy}
          />
          <Button
            variant="ghost"
            label={cooldown > 0 ? t('auth.resendIn', { count: cooldown }) : t('auth.resend')}
            disabled={cooldown > 0}
            onPress={resend}
          />
        </View>
      }>
      <Txt variant="title" accessibilityRole="header">
        {t('auth.codeTitle')}
      </Txt>
      <Txt tone="muted" style={{ marginTop: space.sm, marginBottom: space.xl }}>
        {t('auth.codeBody', { email })}
      </Txt>
      <TextField
        label={t('auth.codeLabel')}
        value={code}
        onChangeText={(v) => {
          const next = v.replace(/\D/g, '').slice(0, 6);
          setCode(next);
          setError(null);
          if (next.length === 6) void verify(next);
        }}
        keyboardType="number-pad"
        textContentType="oneTimeCode"
        autoComplete="one-time-code"
        maxLength={6}
        autoFocus
        style={{ fontSize: 28, letterSpacing: 8, textAlign: 'center' }}
      />
      <View style={{ gap: space.sm, marginTop: space.md }}>
        {error ? (
          <Banner tone="caution" icon="⚠️">
            {error}
          </Banner>
        ) : null}
        {info ? <Banner tone="success">{info}</Banner> : null}
      </View>
    </Screen>
  );
}
