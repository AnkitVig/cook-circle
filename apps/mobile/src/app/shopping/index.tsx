import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useCreateShoppingList, useGenerateShoppingList, useShoppingLists } from '@/data/cycle2';
import { thisWeek } from '@/features/week';
import { isApiError } from '@/lib/api-error';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, ErrorState, LinkRow, SkeletonList, TextField } from '@/ui/kit';
import { Button, EmptyState, Screen, SectionTitle } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** Shopping lists (C2-D, D-123): generated from the week's plan, or made by hand. */
export default function ShoppingListsScreen() {
  const { t } = useTranslation();
  const { week = thisWeek() } = useLocalSearchParams<{ week?: string }>();
  const lists = useShoppingLists();
  const generate = useGenerateShoppingList();
  const create = useCreateShoppingList();
  const genKey = useActionKey();
  const createKey = useActionKey();
  const [title, setTitle] = useState('');
  const [notice, setNotice] = useState<string | null>(null);

  const fromWeek = async () => {
    setNotice(null);
    try {
      const out = await generate.mutateAsync({ weekStart: week, key: genKey.for(week) });
      genKey.succeeded();
      router.push({ pathname: '/shopping/[id]', params: { id: out.id } });
    } catch (e) {
      setNotice(isApiError(e, 'not_found') ? t('shopping.noPlan') : t('errors.saveFailed'));
    }
  };

  const newList = async () => {
    const name = title.trim();
    if (!name) return;
    try {
      const out = await create.mutateAsync({ title: name, key: createKey.for(name) });
      createKey.succeeded();
      setTitle('');
      router.push({ pathname: '/shopping/[id]', params: { id: out.id } });
    } catch {
      setNotice(t('errors.saveFailed'));
    }
  };

  const active = (lists.data ?? []).filter((l) => l.status === 'active');

  return (
    <Screen edges={[]} refreshing={lists.isRefetching} onRefresh={() => void lists.refetch()}>
      <Banner icon="ℹ️">{t('shopping.tickNote')}</Banner>
      {notice ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {notice}
          </Banner>
        </View>
      ) : null}
      <Button
        icon="🗓️"
        label={t('shopping.generate')}
        accessibilityHint={t('shopping.generateHint')}
        disabled={generate.isPending}
        onPress={fromWeek}
        style={{ marginTop: space.lg }}
      />

      <SectionTitle>{t('shopping.lists')}</SectionTitle>
      {lists.isPending ? (
        <SkeletonList count={2} height={70} />
      ) : lists.isError ? (
        <ErrorState onRetry={() => void lists.refetch()} />
      ) : active.length === 0 ? (
        <EmptyState emoji="🛒" title={t('shopping.emptyTitle')} body={t('shopping.emptyBody')} />
      ) : (
        <View style={{ gap: space.sm }}>
          {active.map((l) => (
            <LinkRow
              key={l.id}
              emoji="🛒"
              title={l.title}
              value={t('shopping.progress', { checked: l.checked_count, total: l.item_count })}
              onPress={() => router.push({ pathname: '/shopping/[id]', params: { id: l.id } })}
            />
          ))}
        </View>
      )}

      <SectionTitle>{t('shopping.newList')}</SectionTitle>
      <View style={{ gap: space.sm }}>
        <TextField
          label={t('shopping.listName')}
          value={title}
          onChangeText={setTitle}
          maxLength={120}
          returnKeyType="done"
          onSubmitEditing={newList}
        />
        <Button
          variant="secondary"
          label={t('shopping.create')}
          disabled={!title.trim() || create.isPending}
          onPress={newList}
        />
      </View>
    </Screen>
  );
}
