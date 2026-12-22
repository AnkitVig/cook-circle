import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, View } from 'react-native';

import {
  useCancelDeletion,
  useMe,
  usePrivacyRequests,
  useRequestDeletion,
  useRequestExport,
  useUpdateConsents,
} from '@/data/hooks';
import { downloadAndShare } from '@/lib/files';
import { ConsentForm, type ConsentChoices } from '@/features/consent-form';
import { Banner, SkeletonList } from '@/ui/kit';
import { Button, Card, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** Privacy & data (E07-T01..T03, D-096): consents, export, and in-app account deletion. */
export default function PrivacyScreen() {
  const { t } = useTranslation();
  const me = useMe();
  const requests = usePrivacyRequests();
  const consents = useUpdateConsents();
  const exportReq = useRequestExport();
  const deletion = useRequestDeletion();
  const cancel = useCancelDeletion();
  const [notice, setNotice] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  if (!me.data) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={2} />
      </Screen>
    );
  }

  const c = me.data.consents;
  const value: ConsentChoices = {
    personalization: !!c.personalization,
    product_analytics: !!c.product_analytics,
    model_training: !!c.model_training,
  };
  const exports = (requests.data ?? []).filter((r) => r.kind === 'export').slice(0, 3);
  const pendingDeletion = me.data.pending_deletion_at;

  const startDeletion = () =>
    Alert.alert(t('privacy.deleteTitle'), t('privacy.deleteConfirm'), [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('privacy.deleteAction'),
        style: 'destructive',
        onPress: async () => {
          try {
            await deletion.mutateAsync({});
          } catch {
            setNotice(t('errors.saveFailed'));
          }
        },
      },
    ]);

  return (
    <Screen
      edges={[]}
      refreshing={requests.isRefetching}
      onRefresh={() => {
        void me.refetch();
        void requests.refetch();
      }}>
      {notice ? (
        <Banner tone="caution" icon="⚠️">
          {notice}
        </Banner>
      ) : null}

      <SectionTitle hint={t('consent.body')}>{t('consent.title')}</SectionTitle>
      <ConsentForm
        value={value}
        disabled={consents.isPending}
        onChange={(next) =>
          consents.mutate({ ...next }, { onError: () => setNotice(t('errors.saveFailed')) })
        }
      />

      <SectionTitle hint={t('privacy.exportHint')}>{t('privacy.exportTitle')}</SectionTitle>
      <View style={{ gap: space.sm }}>
        {exports.map((r) => (
          <Card key={r.id} style={{ gap: 2 }}>
            <Txt variant="label">
              {t('privacy.exportRequested', {
                date: new Date(r.requested_at).toLocaleDateString(),
              })}
            </Txt>
            <Txt variant="caption" tone="muted">
              {t(`privacy.status_${r.status}`, { defaultValue: r.status })}
            </Txt>
            {r.status === 'completed' ? (
              <Button
                variant="secondary"
                icon="⬇️"
                label={t('privacy.download')}
                accessibilityHint={t('privacy.downloadHint')}
                disabled={downloading}
                onPress={async () => {
                  setDownloading(true);
                  try {
                    await downloadAndShare(
                      `/v1/me/privacy-requests/${r.id}/download`,
                      'cookcircle-export.json',
                      'application/json',
                      t('privacy.download'),
                    );
                  } catch {
                    setNotice(t('privacy.downloadFailed'));
                  } finally {
                    setDownloading(false);
                  }
                }}
                style={{ marginTop: space.sm }}
              />
            ) : null}
          </Card>
        ))}
        <Button
          variant="secondary"
          label={t('privacy.exportAction')}
          disabled={exportReq.isPending}
          onPress={async () => {
            try {
              await exportReq.mutateAsync({});
              setNotice(null);
            } catch {
              setNotice(t('errors.saveFailed'));
            }
          }}
        />
      </View>

      <SectionTitle>{t('privacy.deleteTitle')}</SectionTitle>
      {pendingDeletion ? (
        <Card style={{ gap: space.sm }}>
          <Txt>
            {t('privacy.pendingBody', { date: new Date(pendingDeletion).toLocaleDateString() })}
          </Txt>
          <Button
            label={t('privacy.cancelDeletion')}
            disabled={cancel.isPending}
            onPress={() => cancel.mutate({}, { onError: () => setNotice(t('errors.saveFailed')) })}
          />
        </Card>
      ) : (
        <Card style={{ gap: space.sm }}>
          <Txt>{t('privacy.deleteBody')}</Txt>
          <Txt variant="caption" tone="muted">
            {t('privacy.deleteHousehold')}
          </Txt>
          <Button
            variant="danger"
            label={t('privacy.deleteAction')}
            disabled={deletion.isPending}
            onPress={startDeletion}
          />
        </Card>
      )}
    </Screen>
  );
}
