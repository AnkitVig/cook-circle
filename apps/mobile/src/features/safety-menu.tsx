import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, Linking, Pressable, Text, View } from 'react-native';

import { useBlock, useMute, useReport } from '@/data/community';
import { env } from '@/lib/env';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, Sheet, TextField } from '@/ui/kit';
import { Button, OptionCard, Txt } from '@/ui/primitives';
import { space, TOUCH, useTheme } from '@/ui/theme';

import { reportBody, reportChoicesFor, type ReportTarget } from './community-model';

/**
 * The same overflow menu on every user-generated surface (post, comment, profile, recipe):
 * Report, Mute, Block, and the published contact (Apple 1.2, FR-13, D-202).
 */
export function SafetyMenu({
  target,
  targetId,
  handle,
  label,
  extra,
}: {
  target: ReportTarget;
  targetId: string;
  /** The author; block/mute are offered when known and not me. */
  handle?: string | null;
  /** What the menu is about, for screen readers ("post by Maya"). */
  label: string;
  /** Owner actions (edit/delete) shown at the top of the menu. */
  extra?: { label: string; destructive?: boolean; onPress: () => void }[];
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const [open, setOpen] = useState(false);
  const [reporting, setReporting] = useState(false);

  const blockM = useBlock();
  const muteM = useMute();

  const confirmBlock = () => {
    setOpen(false);
    if (!handle) return;
    Alert.alert(t('safety.blockTitle', { handle }), t('safety.blockBody'), [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('safety.block'),
        style: 'destructive',
        onPress: () =>
          blockM.mutate(
            { handle, on: true },
            {
              onSuccess: () => Alert.alert(t('safety.blockedTitle'), t('safety.blockedBody')),
              onError: () => Alert.alert(t('errors.title'), t('errors.actionFailed')),
            },
          ),
      },
    ]);
  };

  const doMute = () => {
    setOpen(false);
    if (!handle) return;
    muteM.mutate(
      { handle, on: true },
      {
        onSuccess: () => Alert.alert(t('safety.mutedTitle'), t('safety.mutedBody', { handle })),
        onError: () => Alert.alert(t('errors.title'), t('errors.actionFailed')),
      },
    );
  };

  return (
    <>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={t('safety.menuLabel', { what: label })}
        hitSlop={8}
        onPress={() => setOpen(true)}
        style={{ width: TOUCH, height: TOUCH, alignItems: 'center', justifyContent: 'center' }}>
        <Text style={{ color: theme.textMuted, fontSize: 22, fontWeight: '800' }}>⋯</Text>
      </Pressable>

      <Sheet visible={open} onClose={() => setOpen(false)} title={t('safety.menuTitle')}>
        {(extra ?? []).map((e) => (
          <Button
            key={e.label}
            variant={e.destructive ? 'danger' : 'secondary'}
            label={e.label}
            onPress={() => {
              setOpen(false);
              e.onPress();
            }}
          />
        ))}
        <Button
          variant="secondary"
          icon="🚩"
          label={t('safety.report')}
          onPress={() => {
            setOpen(false);
            // iOS can't present a second modal while the first is still dismissing.
            setTimeout(() => setReporting(true), 400);
          }}
        />
        {handle ? (
          <>
            <Button
              variant="secondary"
              icon="🔇"
              label={t('safety.mute', { handle })}
              onPress={doMute}
            />
            <Button
              variant="danger"
              icon="⛔"
              label={t('safety.blockUser', { handle })}
              onPress={confirmBlock}
            />
          </>
        ) : null}
        <Button
          variant="ghost"
          label={t('safety.contact')}
          accessibilityHint={t('safety.contactHint')}
          onPress={() => void Linking.openURL(env.supportUrl)}
        />
      </Sheet>

      {reporting ? (
        <ReportSheet
          target={target}
          targetId={targetId}
          handle={handle}
          onClose={() => setReporting(false)}
          onBlock={handle ? confirmBlock : undefined}
        />
      ) : null}
    </>
  );
}

function ReportSheet({
  target,
  targetId,
  handle,
  onClose,
  onBlock,
}: {
  target: ReportTarget;
  targetId: string;
  handle?: string | null;
  onClose: () => void;
  onBlock?: () => void;
}) {
  const { t } = useTranslation();
  const report = useReport();
  const key = useActionKey();
  const [choice, setChoice] = useState<string | null>(null);
  const [details, setDetails] = useState('');
  const [sent, setSent] = useState(false);
  const choices = reportChoicesFor(target);
  const urgent = choices.find((c) => c.id === choice)?.urgent;

  const submit = async () => {
    if (!choice) return;
    const body = reportBody(target, targetId, choice, details);
    try {
      await report.mutateAsync({ body, key: key.for(signatureOf(body)) });
      key.succeeded();
      setSent(true);
    } catch {
      // Banner below.
    }
  };

  return (
    <Sheet
      visible
      onClose={onClose}
      title={sent ? t('safety.reportedTitle') : t('safety.reportTitle')}>
      {sent ? (
        <View style={{ gap: space.sm }}>
          <Txt>{t('safety.reportedBody')}</Txt>
          {onBlock ? (
            <Button variant="danger" label={t('safety.blockUser', { handle })} onPress={onBlock} />
          ) : null}
          <Button label={t('common.done')} onPress={onClose} />
        </View>
      ) : (
        <>
          <Txt variant="caption" tone="muted">
            {t('safety.reportBody')}
          </Txt>
          <View accessibilityRole="radiogroup" style={{ gap: space.sm }}>
            {choices.map((c) => (
              <OptionCard
                key={c.id}
                title={t(`safety.reason_${c.id}`)}
                selected={choice === c.id}
                onPress={() => setChoice(c.id)}
              />
            ))}
          </View>
          {urgent ? (
            <Banner tone="caution" icon="💛">
              {t('safety.urgentNote')}
            </Banner>
          ) : null}
          <TextField
            label={t('safety.details')}
            value={details}
            onChangeText={setDetails}
            maxLength={1000}
            multiline
            hint={t('safety.detailsHint')}
          />
          {report.isError ? (
            <Banner tone="caution" icon="⚠️">
              {t('errors.actionFailed')}
            </Banner>
          ) : null}
          <Button
            label={t('safety.send')}
            disabled={!choice || report.isPending}
            onPress={submit}
          />
        </>
      )}
    </Sheet>
  );
}
