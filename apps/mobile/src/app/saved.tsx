import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useSaved } from '@/data/hooks';
import { ErrorState, LinkRow, SkeletonList } from '@/ui/kit';
import { EmptyState, Screen } from '@/ui/primitives';
import { space } from '@/ui/theme';

export default function SavedScreen() {
  const { t } = useTranslation();
  const saved = useSaved();
  return (
    <Screen edges={[]} refreshing={saved.isRefetching} onRefresh={() => void saved.refetch()}>
      {saved.isPending ? (
        <SkeletonList count={3} height={70} />
      ) : saved.isError ? (
        <ErrorState onRetry={() => void saved.refetch()} />
      ) : (saved.data ?? []).length === 0 ? (
        <EmptyState emoji="⭐" title={t('saved.emptyTitle')} body={t('saved.emptyBody')} />
      ) : (
        <View style={{ gap: space.sm }}>
          {(saved.data ?? []).map((s) => (
            <LinkRow
              key={s.recipe_id}
              emoji={s.emoji ?? '🍽️'}
              title={s.title}
              value={
                s.available
                  ? `${t(`cuisine.${s.cuisine}`, { defaultValue: s.cuisine })} · ${t('common.minutes', { count: s.minutes })}`
                  : t('saved.unavailable')
              }
              onPress={() =>
                s.available && router.push({ pathname: '/recipe/[id]', params: { id: s.slug } })
              }
            />
          ))}
        </View>
      )}
    </Screen>
  );
}
