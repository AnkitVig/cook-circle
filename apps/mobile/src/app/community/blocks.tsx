import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useBlock, useBlocksAndMutes, useMute } from '@/data/community';
import { Avatar } from '@/features/avatar';
import { ErrorState, SkeletonList } from '@/ui/kit';
import { Button, Card, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** People you blocked or muted, with a way to undo each. */
export default function BlocksScreen() {
  const { t } = useTranslation();
  const { blocks, mutes } = useBlocksAndMutes();
  const blockM = useBlock();
  const muteM = useMute();

  const list = (
    q: typeof blocks,
    action: (handle: string) => void,
    actionLabel: (handle: string) => string,
    empty: string,
  ) =>
    q.isPending ? (
      <SkeletonList count={1} height={60} />
    ) : q.isError ? (
      <ErrorState onRetry={() => void q.refetch()} />
    ) : (q.data ?? []).length === 0 ? (
      <Txt tone="muted">{empty}</Txt>
    ) : (
      <View style={{ gap: space.sm }}>
        {(q.data ?? []).map((p) => (
          <Card
            key={p.handle}
            style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
            <Avatar mediaId={p.avatar_media_id} name={p.display_name} />
            <View style={{ flex: 1 }}>
              <Txt variant="label">{p.display_name}</Txt>
              <Txt variant="caption" tone="muted">{`@${p.handle}`}</Txt>
            </View>
            <Button
              variant="secondary"
              label={actionLabel(p.handle)}
              onPress={() => action(p.handle)}
            />
          </Card>
        ))}
      </View>
    );

  return (
    <Screen edges={[]}>
      <SectionTitle hint={t('community.blockedHint')}>{t('community.blocked')}</SectionTitle>
      {list(
        blocks,
        (handle) => blockM.mutate({ handle, on: false }),
        (handle) => t('safety.unblock', { handle }),
        t('community.noneBlocked'),
      )}
      <SectionTitle hint={t('community.mutedHint')}>{t('community.muted')}</SectionTitle>
      {list(
        mutes,
        (handle) => muteM.mutate({ handle, on: false }),
        (handle) => t('safety.unmute', { handle }),
        t('community.noneMuted'),
      )}
    </Screen>
  );
}
