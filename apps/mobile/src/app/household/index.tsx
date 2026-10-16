import type { InviteCreated, MemberOut } from 'api-client';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, Share, View } from 'react-native';

import {
  useCreateInvite,
  useHousehold,
  useInvites,
  useLeaveHousehold,
  useRemoveMember,
  useRevokeInvite,
  useTransferOwnership,
} from '@/data/hooks';
import { isApiError } from '@/lib/api-error';
import { isValidEmail } from '@/lib/auth';
import { Banner, ErrorState, SkeletonList, TextField } from '@/ui/kit';
import { Button, Card, Pill, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * Household (FR-02, E02-T04/T05). Members see names and roles only — never anyone's targets
 * or diary (constitution II). Owners invite, revoke, remove and transfer; members can leave.
 */
export default function HouseholdScreen() {
  const { t } = useTranslation();
  const household = useHousehold();
  const owner = household.data?.my_role === 'owner';
  const invites = useInvites(owner);
  const createInvite = useCreateInvite();
  const revoke = useRevokeInvite();
  const removeMember = useRemoveMember();
  const transfer = useTransferOwnership();
  const leave = useLeaveHousehold();
  const [email, setEmail] = useState('');
  const [created, setCreated] = useState<InviteCreated | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [now] = useState(() => Date.now());

  if (household.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={2} />
      </Screen>
    );
  }
  if (household.isError || !household.data) {
    return (
      <Screen edges={[]}>
        <ErrorState onRetry={() => void household.refetch()} />
      </Screen>
    );
  }
  const h = household.data;
  const pending = (invites.data ?? []).filter(
    (i) => !i.accepted_at && !i.revoked_at && new Date(i.expires_at).getTime() > now,
  );
  const name = (m: MemberOut) => m.display_name || t('household.unnamed');

  const invite = async () => {
    setNotice(null);
    try {
      setCreated(await createInvite.mutateAsync({ email: email.trim() }));
      setEmail('');
    } catch (e) {
      setNotice(isApiError(e, 429) ? t('household.tooManyInvites') : t('errors.saveFailed'));
    }
  };

  const share = (inv: InviteCreated) =>
    Share.share({ message: t('household.shareMessage', { code: inv.code, url: inv.url }) });

  const confirm = (title: string, body: string, action: string, run: () => Promise<unknown>) =>
    Alert.alert(title, body, [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: action,
        style: 'destructive',
        onPress: async () => {
          setNotice(null);
          try {
            await run();
          } catch (e) {
            setNotice(
              isApiError(e, 'transfer_ownership_first')
                ? t('household.transferFirst')
                : isApiError(e, 'only_member')
                  ? t('household.onlyMember')
                  : t('errors.saveFailed'),
            );
          }
        },
      },
    ]);

  return (
    <Screen
      edges={[]}
      refreshing={household.isRefetching}
      onRefresh={() => {
        void household.refetch();
        if (owner) void invites.refetch();
      }}>
      <Txt variant="title" accessibilityRole="header">
        {h.name}
      </Txt>
      <Txt tone="muted">{t('household.roleLine', { role: t(`household.role_${h.my_role}`) })}</Txt>
      <View style={{ marginTop: space.md }}>
        <Banner icon="🔒">{t('household.privacyNote')}</Banner>
      </View>
      {notice ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="ℹ️">
            {notice}
          </Banner>
        </View>
      ) : null}

      <SectionTitle>{t('household.members', { count: h.members.length })}</SectionTitle>
      <View style={{ gap: space.sm }}>
        {h.members.map((m) => (
          <Card key={m.user_id} style={{ gap: space.sm }}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
              <Txt variant="label" style={{ flex: 1 }}>
                {m.is_me ? t('household.you', { name: name(m) }) : name(m)}
              </Txt>
              <Pill
                tone={m.role === 'owner' ? 'primary' : 'neutral'}
                label={t(`household.role_${m.role}`)}
              />
            </View>
            {owner && !m.is_me ? (
              <View style={{ flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
                <Button
                  variant="secondary"
                  label={t('household.makeOwner')}
                  accessibilityHint={name(m)}
                  onPress={() =>
                    confirm(
                      t('household.makeOwnerTitle', { name: name(m) }),
                      t('household.makeOwnerBody'),
                      t('household.makeOwner'),
                      () => transfer.mutateAsync({ userId: m.user_id }),
                    )
                  }
                />
                <Button
                  variant="danger"
                  label={t('household.remove')}
                  accessibilityHint={name(m)}
                  onPress={() =>
                    confirm(
                      t('household.removeTitle', { name: name(m) }),
                      t('household.removeBody'),
                      t('household.remove'),
                      () => removeMember.mutateAsync({ userId: m.user_id }),
                    )
                  }
                />
              </View>
            ) : null}
          </Card>
        ))}
      </View>

      {owner ? (
        <>
          <SectionTitle hint={t('household.inviteHint')}>{t('household.invite')}</SectionTitle>
          {created ? (
            <Card style={{ gap: space.sm }}>
              <Txt variant="label">{t('household.inviteCreated')}</Txt>
              <Txt
                variant="title"
                selectable
                accessibilityLabel={t('household.codeLabel', {
                  code: created.code.split('').join(' '),
                })}>
                {created.code}
              </Txt>
              <Txt variant="caption" tone="muted">
                {t('household.inviteOnce', {
                  date: new Date(created.expires_at).toLocaleDateString(),
                })}
              </Txt>
              <Button icon="📤" label={t('household.share')} onPress={() => void share(created)} />
              <Button variant="ghost" label={t('common.done')} onPress={() => setCreated(null)} />
            </Card>
          ) : (
            <View style={{ gap: space.sm }}>
              <TextField
                label={t('household.inviteEmail')}
                value={email}
                onChangeText={setEmail}
                autoCapitalize="none"
                autoCorrect={false}
                keyboardType="email-address"
              />
              <Button
                label={t('household.sendInvite')}
                disabled={!isValidEmail(email) || createInvite.isPending}
                onPress={invite}
              />
            </View>
          )}
          {pending.length > 0 ? (
            <>
              <SectionTitle>{t('household.pending', { count: pending.length })}</SectionTitle>
              <View style={{ gap: space.sm }}>
                {pending.map((i) => (
                  <Card
                    key={i.id}
                    style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
                    <Txt variant="caption" tone="muted" style={{ flex: 1 }}>
                      {t('household.expires', {
                        date: new Date(i.expires_at).toLocaleDateString(),
                      })}
                    </Txt>
                    <Button
                      variant="ghost"
                      label={t('household.revoke')}
                      onPress={() => revoke.mutate({ id: i.id })}
                    />
                  </Card>
                ))}
              </View>
            </>
          ) : null}
        </>
      ) : null}

      <SectionTitle>{t('household.other')}</SectionTitle>
      <View style={{ gap: space.sm }}>
        <Button
          variant="secondary"
          label={t('household.joinTitle')}
          onPress={() => router.push('/household/join')}
        />
        {h.members.length > 1 ? (
          <Button
            variant="danger"
            label={t('household.leave')}
            onPress={() =>
              confirm(
                t('household.leaveTitle'),
                t('household.leaveBody'),
                t('household.leave'),
                () => leave.mutateAsync({}),
              )
            }
          />
        ) : null}
      </View>
    </Screen>
  );
}
