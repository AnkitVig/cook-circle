import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useSwitch } from '@/data/cycle2';
import { useCommunityAvailable, useMyPublicProfile } from '@/data/community';
import { useCirclesAvailable, useGatheringsAvailable } from '@/data/social-circle';
import { Button, EmptyState, OptionCard, Screen, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * One Share button (spec 020 FR-001). Few, big choices in plain words; each says what happens
 * next. Nothing is posted from here: every path ends on a screen with a preview and a Share tap.
 */
export default function ShareHub() {
  const { t } = useTranslation();
  const available = useCommunityAvailable();
  const posting = useSwitch('social.posting.enabled');
  const profile = useMyPublicProfile();
  const circles = useCirclesAvailable();
  const gatherings = useGatheringsAvailable();

  if (!available || !posting) {
    return (
      <Screen edges={[]}>
        <EmptyState
          emoji="📸"
          title={t('community.postingOffTitle')}
          body={t('community.postingOffBody')}
        />
      </Screen>
    );
  }
  if (profile.isSuccess && !profile.data) {
    return (
      <Screen edges={[]}>
        <EmptyState emoji="🫶" title={t('community.joinTitle')} body={t('community.joinBody')}>
          <Button
            label={t('community.joinAction')}
            onPress={() => router.replace('/community/setup')}
          />
        </EmptyState>
      </Screen>
    );
  }

  return (
    <Screen edges={[]} contentStyle={{ gap: space.md }}>
      <Txt variant="display" accessibilityRole="header">
        {t('share.title')}
      </Txt>
      <Txt tone="muted">{t('share.intro')}</Txt>
      <View style={{ gap: space.sm }}>
        <OptionCard
          emoji="📸"
          title={t('share.snapTitle')}
          description={t('share.snapDesc')}
          selected={false}
          onPress={() => router.push({ pathname: '/community/compose', params: { kind: 'photo' } })}
        />
        <OptionCard
          emoji="🍳"
          title={t('share.tonightTitle')}
          description={t('share.tonightDesc')}
          selected={false}
          onPress={() => router.push({ pathname: '/share/cooking', params: { when: 'tonight' } })}
        />
        <OptionCard
          emoji="🗓️"
          title={t('share.weekTitle')}
          description={t('share.weekDesc')}
          selected={false}
          onPress={() => router.push({ pathname: '/share/cooking', params: { when: 'week' } })}
        />
        {gatherings ? (
          <OptionCard
            emoji="🥘"
            title={t('share.gatheringTitle')}
            description={t('share.gatheringDesc')}
            selected={false}
            onPress={() => router.push('/gatherings/new')}
          />
        ) : null}
        {circles ? (
          <OptionCard
            emoji="🔒"
            title={t('share.circleTitle')}
            description={t('share.circleDesc')}
            selected={false}
            onPress={() => router.push('/circles')}
          />
        ) : null}
      </View>
    </Screen>
  );
}
