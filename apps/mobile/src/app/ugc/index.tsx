import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useSwitch } from '@/data/cycle2';
import { useMyRecipes } from '@/data/community';
import { ErrorState, LinkRow, SkeletonList } from '@/ui/kit';
import { Button, EmptyState, Screen } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** My recipes (E13). Hidden unless `ugc.recipes.enabled`. */
export default function MyRecipesScreen() {
  const { t } = useTranslation();
  const enabled = useSwitch('ugc.recipes.enabled');
  const recipes = useMyRecipes(enabled);

  if (!enabled) {
    return (
      <Screen edges={[]}>
        <EmptyState emoji="📝" title={t('ugc.unavailableTitle')} body={t('ugc.unavailableBody')} />
      </Screen>
    );
  }

  return (
    <Screen edges={[]} refreshing={recipes.isRefetching} onRefresh={() => void recipes.refetch()}>
      <Button icon="➕" label={t('ugc.new')} onPress={() => router.push('/ugc/edit')} />
      <View style={{ gap: space.sm, marginTop: space.lg }}>
        {recipes.isPending ? (
          <SkeletonList count={2} height={60} />
        ) : recipes.isError ? (
          <ErrorState onRetry={() => void recipes.refetch()} />
        ) : (recipes.data ?? []).length === 0 ? (
          <EmptyState emoji="📝" title={t('ugc.emptyTitle')} body={t('ugc.emptyBody')} />
        ) : (
          (recipes.data ?? []).map((r) => (
            <LinkRow
              key={r.id}
              emoji="📝"
              title={r.title}
              value={[
                t(`ugc.tier_${r.trust_tier}`),
                r.nutrition_status === 'complete' ? null : t('ugc.nutritionIncomplete'),
              ]
                .filter(Boolean)
                .join(' · ')}
              onPress={() => router.push({ pathname: '/ugc/[id]', params: { id: r.id } })}
            />
          ))
        )}
      </View>
    </Screen>
  );
}
