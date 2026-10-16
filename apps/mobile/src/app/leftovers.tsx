import type { LeftoverOut } from 'api-client';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, Text, View } from 'react-native';

import { useCreateLeftovers, useDiscardLeftovers, useLeftovers } from '@/data/cycle2';
import { useCookEvents, useLogIntake } from '@/data/hooks';
import { localDate } from '@/features/diary-format';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, ErrorState, SkeletonList } from '@/ui/kit';
import { Button, Card, EmptyState, Screen, SectionTitle, Stepper, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

const fmtDate = (d: string) =>
  new Date(`${d}T12:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });

/**
 * Leftovers (C2-D, D-124): cooked portions kept for later. They never touch the raw-ingredient
 * kitchen and never log anyone's food; "use by" is the household's own reminder, not a safety
 * date.
 */
export default function LeftoversScreen() {
  const { t } = useTranslation();
  const leftovers = useLeftovers();
  const cooks = useCookEvents(30);
  const create = useCreateLeftovers();
  const keepKey = useActionKey();
  const [notice, setNotice] = useState<string | null>(null);

  const stored = new Set((leftovers.data ?? []).map((l) => l.cook_event_id));
  const unstored = (cooks.data ?? []).filter(
    (c) => c.status === 'confirmed' && Number(c.portions_remaining) > 0 && !stored.has(c.id),
  );
  const active = (leftovers.data ?? []).filter((l) => l.status === 'active');

  return (
    <Screen
      edges={[]}
      refreshing={leftovers.isRefetching}
      onRefresh={() => {
        void leftovers.refetch();
        void cooks.refetch();
      }}>
      <Banner icon="ℹ️">{t('leftovers.note')}</Banner>
      {notice ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {notice}
          </Banner>
        </View>
      ) : null}

      <SectionTitle>{t('leftovers.stored')}</SectionTitle>
      {leftovers.isPending ? (
        <SkeletonList count={2} height={90} />
      ) : leftovers.isError ? (
        <ErrorState onRetry={() => void leftovers.refetch()} />
      ) : active.length === 0 ? (
        <EmptyState emoji="🥡" title={t('leftovers.emptyTitle')} body={t('leftovers.emptyBody')} />
      ) : (
        <View style={{ gap: space.sm }}>
          {active.map((l) => (
            <LeftoverCard
              key={l.id}
              batch={l}
              onError={setNotice}
              onChanged={() => void leftovers.refetch()}
            />
          ))}
        </View>
      )}

      {unstored.length > 0 ? (
        <>
          <SectionTitle hint={t('leftovers.fromCooksHint')}>
            {t('leftovers.fromCooks')}
          </SectionTitle>
          <View style={{ gap: space.sm }}>
            {unstored.map((c) => (
              <Card
                key={c.id}
                style={{ flexDirection: 'row', alignItems: 'center', gap: space.md }}>
                <Text style={{ fontSize: 26 }} accessible={false}>
                  {c.emoji ?? '🍲'}
                </Text>
                <View style={{ flex: 1 }}>
                  <Txt variant="label">{c.title}</Txt>
                  <Txt variant="caption" tone="muted">
                    {t('diary.portionsLeft', { count: Number(c.portions_remaining) })}
                  </Txt>
                </View>
                <Button
                  variant="secondary"
                  label={t('leftovers.keep')}
                  accessibilityLabel={t('leftovers.keepLabel', { title: c.title })}
                  disabled={create.isPending}
                  onPress={async () => {
                    const body = { cook_event_id: c.id };
                    try {
                      await create.mutateAsync({ body, key: keepKey.for(signatureOf(body)) });
                      keepKey.succeeded();
                    } catch {
                      setNotice(t('errors.saveFailed'));
                    }
                  }}
                />
              </Card>
            ))}
          </View>
        </>
      ) : null}
    </Screen>
  );
}

function LeftoverCard({
  batch,
  onError,
  onChanged,
}: {
  batch: LeftoverOut;
  onError: (msg: string) => void;
  onChanged: () => void;
}) {
  const { t } = useTranslation();
  const discard = useDiscardLeftovers();
  const log = useLogIntake();
  const logKey = useActionKey();
  const portionsLeft = Number(batch.portions);
  const [portions, setPortions] = useState(Math.min(1, portionsLeft));
  const [logged, setLogged] = useState(false);
  const today = localDate();
  const past = batch.use_by_hint !== null && batch.use_by_hint < today;

  const logPortion = async () => {
    const body = {
      kind: 'cook_portion' as const,
      cook_event_id: batch.cook_event_id,
      portions: String(portions),
    };
    try {
      await log.mutateAsync({ body, key: logKey.for(signatureOf([batch.id, body])) });
      logKey.succeeded();
      setLogged(true);
      onChanged();
    } catch (e) {
      onError(
        isApiError(e, 'portion_exceeds_batch') ? t('diary.exceedsBatch') : t('errors.saveFailed'),
      );
    }
  };

  return (
    <Card style={{ gap: space.sm }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md }}>
        <Text style={{ fontSize: 28 }} accessible={false}>
          {batch.emoji ?? '🥡'}
        </Text>
        <View style={{ flex: 1, gap: 2 }}>
          <Txt variant="label">{batch.title}</Txt>
          <Txt variant="caption" tone="muted">
            {[
              t('diary.portions', { count: portionsLeft }),
              t(`leftovers.loc_${batch.location}`),
              t('leftovers.storedOn', { date: fmtDate(batch.stored_on) }),
            ].join(' · ')}
          </Txt>
          {batch.use_by_hint ? (
            <Txt variant="caption" tone={past ? 'caution' : 'muted'}>
              {t('leftovers.useByHint', { date: fmtDate(batch.use_by_hint) })}
            </Txt>
          ) : null}
        </View>
      </View>
      {logged ? (
        <Banner tone="success" icon="🔒">
          {t('cook.logged')}
        </Banner>
      ) : portionsLeft > 0 ? (
        <>
          <Stepper
            label={t('cook.portions')}
            value={portions}
            onChange={setPortions}
            step={0.5}
            min={0.5}
            max={portionsLeft}
          />
          <Button
            variant="secondary"
            label={t('leftovers.logPortion')}
            accessibilityHint={t('cook.logHint')}
            disabled={log.isPending}
            onPress={logPortion}
          />
        </>
      ) : null}
      <Button
        variant="ghost"
        label={t('leftovers.discard')}
        accessibilityLabel={t('leftovers.discardLabel', { title: batch.title })}
        disabled={discard.isPending}
        onPress={() =>
          Alert.alert(t('leftovers.discardTitle'), t('leftovers.discardBody'), [
            { text: t('common.cancel'), style: 'cancel' },
            {
              text: t('leftovers.discard'),
              style: 'destructive',
              onPress: () =>
                discard.mutate(
                  { id: batch.id },
                  { onError: () => onError(t('errors.saveFailed')) },
                ),
            },
          ])
        }
      />
    </Card>
  );
}
