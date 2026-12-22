import type { MyCaseOut } from 'api-client';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Linking, View } from 'react-native';

import { useAppeal, useMyCases } from '@/data/community';
import { env } from '@/lib/env';
import { Banner, ErrorState, Sheet, SkeletonList, TextField } from '@/ui/kit';
import { Button, Card, EmptyState, Pill, Screen, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * Decisions about things I shared, and appeals (gap 15). Reports about other people are never
 * shown here; open reports against me are never revealed (D-168).
 */
export default function ModerationScreen() {
  const { t } = useTranslation();
  const cases = useMyCases();
  const [appealFor, setAppealFor] = useState<MyCaseOut | null>(null);

  return (
    <Screen edges={[]} refreshing={cases.isRefetching} onRefresh={() => void cases.refetch()}>
      <Txt tone="muted" style={{ marginBottom: space.lg }}>
        {t('moderation.body')}
      </Txt>
      {cases.isPending ? (
        <SkeletonList count={2} height={80} />
      ) : cases.isError ? (
        <ErrorState onRetry={() => void cases.refetch()} />
      ) : (cases.data ?? []).length === 0 ? (
        <EmptyState
          emoji="🛡️"
          title={t('moderation.emptyTitle')}
          body={t('moderation.emptyBody')}
        />
      ) : (
        <View style={{ gap: space.sm }}>
          {(cases.data ?? []).map((c) => (
            <Card key={c.case_id} style={{ gap: space.xs }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
                <Txt variant="label" style={{ flex: 1 }}>
                  {t(`moderation.target_${c.target_type}`, { defaultValue: c.target_type })}
                </Txt>
                <Pill
                  tone="neutral"
                  label={t(`moderation.status_${c.status}`, { defaultValue: c.status })}
                />
              </View>
              {c.last_action ? (
                <Txt variant="caption" tone="muted">
                  {t('moderation.action', {
                    action: t(`moderation.action_${c.last_action}`, {
                      defaultValue: c.last_action,
                    }),
                  })}
                </Txt>
              ) : null}
              <Txt variant="caption" tone="muted">
                {t('moderation.opened', { date: new Date(c.opened_at).toLocaleDateString() })}
              </Txt>
              {c.appeal_status ? (
                <Txt variant="caption">
                  {t('moderation.appealStatus', {
                    status: t(`moderation.appeal_${c.appeal_status}`, {
                      defaultValue: c.appeal_status,
                    }),
                  })}
                </Txt>
              ) : c.appealable ? (
                <Button
                  variant="secondary"
                  label={t('moderation.appeal')}
                  onPress={() => setAppealFor(c)}
                />
              ) : null}
            </Card>
          ))}
        </View>
      )}
      <Button
        variant="ghost"
        label={t('safety.contact')}
        onPress={() => void Linking.openURL(env.supportUrl)}
        style={{ marginTop: space.xl }}
      />
      {appealFor ? <AppealSheet c={appealFor} onClose={() => setAppealFor(null)} /> : null}
    </Screen>
  );
}

function AppealSheet({ c, onClose }: { c: MyCaseOut; onClose: () => void }) {
  const { t } = useTranslation();
  const appeal = useAppeal();
  const [body, setBody] = useState('');
  const [due, setDue] = useState<string | null>(null);
  return (
    <Sheet visible onClose={onClose} title={t('moderation.appealTitle')}>
      {due ? (
        <>
          <Txt>{t('moderation.appealSent', { date: new Date(due).toLocaleDateString() })}</Txt>
          <Button label={t('common.done')} onPress={onClose} />
        </>
      ) : (
        <>
          <Txt variant="caption" tone="muted">
            {t('moderation.appealBody')}
          </Txt>
          <TextField
            label={t('moderation.appealField')}
            value={body}
            onChangeText={setBody}
            multiline
            maxLength={2000}
          />
          {appeal.isError ? (
            <Banner tone="caution" icon="⚠️">
              {t('errors.saveFailed')}
            </Banner>
          ) : null}
          <Button
            label={t('moderation.sendAppeal')}
            disabled={!body.trim() || appeal.isPending}
            onPress={async () => {
              try {
                const out = await appeal.mutateAsync({ caseId: c.case_id, body: body.trim() });
                setDue(out.sla_due_at);
              } catch {
                // Banner above.
              }
            }}
          />
        </>
      )}
    </Sheet>
  );
}
