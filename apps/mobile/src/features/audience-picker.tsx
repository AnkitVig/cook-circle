import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useCircles, useCirclesAvailable } from '@/data/social-circle';
import { Banner } from '@/ui/kit';
import { Chip, ChipRow, OptionCard, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

import type { Audience } from './cooking-card';

/**
 * Who sees a share (spec 020 FR-005): Friends (the default), one private circle, or Public.
 * Plain words and big targets; the line under the choices says exactly who will see it.
 */
export function AudiencePicker({
  value,
  onChange,
  allowPublic = true,
}: {
  value: Audience;
  onChange: (a: Audience) => void;
  allowPublic?: boolean;
}) {
  const { t } = useTranslation();
  const circlesOn = useCirclesAvailable();
  const circles = useCircles();
  const mine = circles.data?.circles ?? [];
  const chosenCircle =
    value.visibility === 'circle' ? mine.find((c) => c.id === value.circleId) : undefined;

  const preview =
    value.visibility === 'public'
      ? t('share.previewPublic')
      : value.visibility === 'circle'
        ? t('share.previewCircle', { name: chosenCircle?.name ?? '' })
        : t('share.previewFriends');

  return (
    <View style={{ gap: space.sm }}>
      <View accessibilityRole="radiogroup" style={{ gap: space.sm }}>
        <OptionCard
          mode="radio"
          emoji="🫶"
          title={t('share.audienceFriends')}
          description={t('share.audienceFriendsDesc')}
          selected={value.visibility === 'followers'}
          onPress={() => onChange({ visibility: 'followers' })}
        />
        {circlesOn && mine.length > 0 ? (
          <OptionCard
            mode="radio"
            emoji="🔒"
            title={t('share.audienceCircle')}
            description={t('share.audienceCircleDesc')}
            selected={value.visibility === 'circle'}
            onPress={() => onChange({ visibility: 'circle', circleId: mine[0].id })}
          />
        ) : null}
        {allowPublic ? (
          <OptionCard
            mode="radio"
            emoji="🌍"
            title={t('share.audiencePublic')}
            description={t('share.audiencePublicDesc')}
            selected={value.visibility === 'public'}
            onPress={() => onChange({ visibility: 'public' })}
          />
        ) : null}
      </View>
      {value.visibility === 'circle' && mine.length > 1 ? (
        <>
          <Txt variant="label">{t('share.whichCircle')}</Txt>
          <ChipRow>
            {mine.map((c) => (
              <Chip
                key={c.id}
                mode="radio"
                label={c.name}
                selected={value.circleId === c.id}
                onPress={() => onChange({ visibility: 'circle', circleId: c.id })}
              />
            ))}
          </ChipRow>
        </>
      ) : null}
      <Banner tone="neutral" icon="👀">
        {preview}
      </Banner>
    </View>
  );
}
