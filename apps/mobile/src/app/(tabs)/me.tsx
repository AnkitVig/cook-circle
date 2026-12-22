import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { Alert, StyleSheet, Text, View } from 'react-native';

import { RECIPE_BY_ID } from '@/domain/recipes';
import type { Preferences, Targets } from '@/domain/types';
import { useCookEvents, useMe, useUndoCook } from '@/data/hooks';
import { useCommunityAvailable, useMyPublicProfile } from '@/data/community';
import { useSwitch } from '@/data/cycle2';
import { signOutEverywhere } from '@/data/providers';
import { useIsAccount, useProfileSource } from '@/features/adapters';
import { ChatEntryRow } from '@/features/chat-parts';
import { isApiError } from '@/lib/api-error';
import { accountsAvailable } from '@/lib/env';
import { useActionKey } from '@/lib/use-action-key';
import { useAppStore } from '@/store/app-store';
import { useSessionStore } from '@/store/session-store';
import { Banner, LinkRow } from '@/ui/kit';
import { Button, Card, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { CUISINE_FLAG, space } from '@/ui/theme';

function usePrefLines(prefs: Preferences, targets: Targets) {
  const { t } = useTranslation();
  const dietLine = [
    t(`diet.${prefs.diet}`),
    ...prefs.exclusions.map((e) => t(`exclusion.${e}`)),
    prefs.allergens.length
      ? t('me.allergies', { list: prefs.allergens.map((a) => t(`allergen.${a}`)).join(', ') })
      : t('me.noAllergies'),
  ].join(' · ');
  const dash = t('common.dash');
  const targetLine =
    targets.mode === 'custom'
      ? `${targets.kcal ?? dash} kcal · P ${targets.proteinG ?? dash} g · C ${targets.carbsG ?? dash} g · F ${targets.fatG ?? dash} g`
      : targets.mode === 'more_protein'
        ? t('onboarding.targetProtein')
        : t('me.targetsNone');
  const cuisineLine = `${prefs.cuisines.map((c) => `${CUISINE_FLAG[c]} ${t(`cuisine.${c}`)}`).join('  ') || t('me.noCuisines')} · ${t('common.people', { count: prefs.householdSize })}`;
  return { dietLine, targetLine, cuisineLine };
}

function PreferenceRows() {
  const { t } = useTranslation();
  const { prefs, targets } = useProfileSource();
  const { dietLine, targetLine, cuisineLine } = usePrefLines(prefs, targets);
  return (
    <View style={{ gap: space.sm }}>
      <LinkRow
        emoji="🌍"
        title={t('me.cuisines')}
        value={cuisineLine}
        hint={t('common.edit')}
        onPress={() => router.push('/onboarding?edit=1')}
      />
      <LinkRow
        emoji="🥗"
        title={t('me.diet')}
        value={`${dietLine} · ${t('me.spice')}: ${t(`spice.${prefs.spice}`)}`}
        hint={t('common.edit')}
        onPress={() => router.push('/onboarding/diet?edit=1')}
      />
      <LinkRow
        emoji="🎯"
        title={t('me.targets')}
        value={targetLine}
        hint={t('common.edit')}
        onPress={() => router.push('/onboarding/targets?edit=1')}
      />
    </View>
  );
}

export default function MeScreen() {
  return useIsAccount() ? <AccountMe /> : <GuestMe />;
}

// ---- Account ----------------------------------------------------------------------------------

function AccountMe() {
  const { t } = useTranslation();
  const me = useMe();
  const cooks = useCookEvents(20);
  const undo = useUndoCook();
  const undoKey = useActionKey();
  const community = useCommunityAvailable();
  const publicProfile = useMyPublicProfile();
  const ugc = useSwitch('ugc.recipes.enabled');
  const planning = useSwitch('planning.enabled');
  const profile = me.data?.profile;
  const deletion = me.data?.pending_deletion_at;

  return (
    <Screen
      refreshing={me.isRefetching}
      onRefresh={() => {
        void me.refetch();
        void cooks.refetch();
      }}>
      <Txt variant="display" accessibilityRole="header">
        {profile?.display_name || t('me.title')}
      </Txt>
      <Txt variant="caption" tone="muted" style={{ marginTop: space.xs }}>
        {`🔒 ${t('me.accountPrivacyNote')}`}
      </Txt>
      {deletion ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⏳">
            {t('privacy.pendingBanner', { date: new Date(deletion).toLocaleDateString() })}
          </Banner>
        </View>
      ) : null}

      <SectionTitle>{t('me.kitchenSection')}</SectionTitle>
      <View style={{ gap: space.sm }}>
        <LinkRow
          emoji="🏡"
          title={t('household.title')}
          value={
            me.data
              ? `${me.data.household.name} · ${t('household.members', { count: me.data.household.members.length })}`
              : undefined
          }
          onPress={() => router.push('/household')}
        />
        <LinkRow emoji="⭐" title={t('saved.title')} onPress={() => router.push('/saved')} />
        <ChatEntryRow />
        {ugc ? (
          <LinkRow emoji="📝" title={t('ugc.myRecipes')} onPress={() => router.push('/ugc')} />
        ) : null}
        {planning ? (
          <LinkRow
            emoji="🗓️"
            title={t('plan.thisWeek')}
            onPress={() => router.push('/plan/week')}
          />
        ) : null}
      </View>

      {community ? (
        <>
          <SectionTitle>{t('community.title')}</SectionTitle>
          <View style={{ gap: space.sm }}>
            <LinkRow
              emoji="👤"
              title={publicProfile.data ? t('community.myProfile') : t('community.joinTitle')}
              value={
                publicProfile.data ? `@${publicProfile.data.handle}` : t('community.joinShort')
              }
              onPress={() =>
                publicProfile.data
                  ? router.push({
                      pathname: '/community/profile/[handle]',
                      params: { handle: publicProfile.data.handle },
                    })
                  : router.push('/community/setup')
              }
            />
            <LinkRow
              emoji="📥"
              title={t('community.requests')}
              onPress={() => router.push('/community/requests')}
            />
            <LinkRow
              emoji="⛔"
              title={t('community.blockedMuted')}
              onPress={() => router.push('/community/blocks')}
            />
            <LinkRow
              emoji="🛡️"
              title={t('moderation.title')}
              onPress={() => router.push('/community/moderation')}
            />
          </View>
        </>
      ) : null}
      <View></View>

      <SectionTitle>{t('me.preferencesSection')}</SectionTitle>
      <PreferenceRows />

      <SectionTitle>{t('settings.title')}</SectionTitle>
      <View style={{ gap: space.sm }}>
        <LinkRow
          emoji="👤"
          title={t('settings.profile')}
          value={
            profile
              ? `${profile.time_zone} · ${t(`settings.units_${profile.unit_system}`, { defaultValue: profile.unit_system })}`
              : undefined
          }
          onPress={() => router.push('/settings/profile')}
        />
        <LinkRow
          emoji="🔔"
          title={t('settings.notifications')}
          onPress={() => router.push('/settings/notifications')}
        />
        <LinkRow
          emoji="⏰"
          title={t('reminders.title')}
          onPress={() => router.push('/settings/reminders')}
        />
        <LinkRow
          emoji="🛡️"
          title={t('settings.privacy')}
          value={t('settings.privacyValue')}
          onPress={() => router.push('/settings/privacy')}
        />
      </View>

      <SectionTitle hint={t('me.historyHint')}>{t('me.history')}</SectionTitle>
      {(cooks.data ?? []).length === 0 ? (
        <Txt tone="muted">{t('me.historyEmpty')}</Txt>
      ) : (
        <View style={{ gap: space.sm }}>
          {(cooks.data ?? []).slice(0, 20).map((c) => (
            <Card key={c.id} style={styles.cook}>
              <Text style={{ fontSize: 26 }} accessible={false}>
                {c.emoji ?? '🍽️'}
              </Text>
              <View style={{ flex: 1 }}>
                <Txt variant="label">{c.title}</Txt>
                <Txt variant="caption" tone="muted">
                  {[
                    new Date(c.cooked_at).toLocaleString(undefined, {
                      dateStyle: 'medium',
                      timeStyle: 'short',
                    }),
                    t('common.servings', { count: Number(c.servings_made) }),
                    c.actor_display_name,
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </Txt>
              </View>
              {c.status === 'undone' ? (
                <Txt variant="caption" tone="muted">
                  {t('me.undone')}
                </Txt>
              ) : (
                <Button
                  variant="ghost"
                  label={t('common.undo')}
                  accessibilityLabel={t('me.undoCook', { title: c.title })}
                  disabled={undo.isPending}
                  onPress={() =>
                    Alert.alert(t('me.undoCook', { title: c.title }), t('me.undoCookBody'), [
                      { text: t('common.cancel'), style: 'cancel' },
                      {
                        text: t('common.undo'),
                        onPress: async () => {
                          try {
                            const out = await undo.mutateAsync({
                              id: c.id,
                              key: undoKey.for(c.id),
                            });
                            undoKey.succeeded();
                            if (out.dependent_intake_entries > 0) {
                              Alert.alert(
                                t('common.undo'),
                                t('cook.dependentIntake', { count: out.dependent_intake_entries }),
                              );
                            }
                          } catch (e) {
                            // Already undone: the wanted outcome; history refetches (onSettled).
                            if (!isApiError(e, 'already_undone')) {
                              Alert.alert(t('errors.title'), t('errors.saveFailed'));
                            }
                          }
                        },
                      },
                    ])
                  }
                />
              )}
            </Card>
          ))}
        </View>
      )}

      <Button
        variant="secondary"
        label={t('settings.signOut')}
        onPress={() =>
          Alert.alert(t('settings.signOut'), t('settings.signOutBody'), [
            { text: t('common.cancel'), style: 'cancel' },
            { text: t('settings.signOut'), onPress: () => void signOutEverywhere() },
          ])
        }
        style={{ marginTop: space.xxl }}
      />
    </Screen>
  );
}

// ---- Guest -------------------------------------------------------------------------------------

function GuestMe() {
  const { t } = useTranslation();
  const cooks = useAppStore((s) => s.cooks);
  const undoCook = useAppStore((s) => s.undoCook);
  const resetAll = useAppStore((s) => s.resetAll);
  const setMode = useSessionStore((s) => s.setMode);

  const confirmReset = () =>
    Alert.alert(t('me.reset'), t('me.resetConfirm'), [
      { text: t('common.cancel'), style: 'cancel' },
      { text: t('me.resetAction'), style: 'destructive', onPress: () => resetAll() },
    ]);

  return (
    <Screen>
      <Txt variant="display" accessibilityRole="header">
        {t('me.title')}
      </Txt>
      <Txt variant="caption" tone="muted" style={{ marginTop: space.xs }}>
        {`🔒 ${t('me.privacyNote')}`}
      </Txt>

      {accountsAvailable ? (
        <Card style={{ marginTop: space.lg, gap: space.sm }}>
          <Txt variant="heading">{t('me.signInTitle')}</Txt>
          <Txt tone="muted">{t('me.signInBody')}</Txt>
          <Button
            label={t('me.signInAction')}
            onPress={() => {
              setMode('undecided');
              router.replace('/welcome');
            }}
          />
        </Card>
      ) : null}

      <View style={{ marginTop: space.xl, gap: space.sm }}>
        <PreferenceRows />
        <LinkRow
          emoji="⏰"
          title={t('reminders.title')}
          onPress={() => router.push('/settings/reminders')}
        />
      </View>

      <SectionTitle>{t('me.history')}</SectionTitle>
      {cooks.length === 0 ? (
        <Txt tone="muted">{t('me.historyEmpty')}</Txt>
      ) : (
        <View style={{ gap: space.sm }}>
          {cooks.slice(0, 20).map((c) => {
            const recipe = RECIPE_BY_ID.get(c.recipeId);
            return (
              <Card key={c.id} style={styles.cook}>
                <Text style={{ fontSize: 26 }} accessible={false}>
                  {recipe?.emoji ?? '🍽️'}
                </Text>
                <View style={{ flex: 1 }}>
                  <Txt variant="label">{recipe?.name ?? c.recipeId}</Txt>
                  <Txt variant="caption" tone="muted">
                    {`${new Date(c.cookedAt).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })} · ${t('common.servings', { count: c.servingsMade })}`}
                  </Txt>
                </View>
                {c.undoneAt ? (
                  <Txt variant="caption" tone="muted">
                    {t('me.undone')}
                  </Txt>
                ) : (
                  <Button
                    variant="ghost"
                    label={t('common.undo')}
                    accessibilityLabel={t('me.undoCook', { title: recipe?.name ?? '' })}
                    onPress={() => undoCook(c.id)}
                  />
                )}
              </Card>
            );
          })}
        </View>
      )}

      <Button
        variant="danger"
        label={t('me.reset')}
        onPress={confirmReset}
        style={{ marginTop: space.xxl }}
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  cook: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md },
});
