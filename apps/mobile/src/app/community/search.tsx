import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Linking, View } from 'react-native';

import { useCommunitySearch } from '@/data/community';
import { Avatar } from '@/features/avatar';
import { useDebounced } from '@/lib/use-debounced';
import { ErrorState, LinkRow, SkeletonList, TextField } from '@/ui/kit';
import { Button, Card, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

type Resource = { name: string; phone?: string; url?: string; region?: string };

/**
 * Community search (gap 13, gap 23). Terms go in a POST body, never the URL. A sensitive query
 * shows the NEDIC support message first; results appear only if the person chooses to go on.
 */
export default function CommunitySearchScreen() {
  const { t } = useTranslation();
  const [q, setQ] = useState('');
  const query = useDebounced(q.trim(), 400);
  const [ackFor, setAckFor] = useState<string | null>(null);
  const search = useCommunitySearch(query, ackFor === query);
  const data = search.data;
  const interstitial = data?.interstitial as
    { title?: string; message?: string; resources?: Resource[] } | null | undefined;

  return (
    <Screen edges={[]}>
      <View style={{ gap: space.md }}>
        <TextField
          label={t('community.searchLabel')}
          value={q}
          onChangeText={setQ}
          placeholder={t('community.searchPlaceholder')}
          autoCapitalize="none"
          autoCorrect={false}
          returnKeyType="search"
          hint={t('community.searchHint')}
        />
        {query.length >= 2 && search.isPending ? <SkeletonList count={2} height={70} /> : null}
        {search.isError ? <ErrorState onRetry={() => void search.refetch()} /> : null}

        {data && interstitial ? (
          <Card style={{ gap: space.sm }}>
            <Txt variant="heading" accessibilityRole="header">
              {t('community.supportTitle')}
            </Txt>
            <Txt>{t('community.supportBody')}</Txt>
            {(interstitial.resources ?? []).map((r) => (
              <View key={r.name} style={{ gap: space.xs }}>
                <Txt variant="label">{r.name}</Txt>
                {r.phone ? (
                  <Button
                    variant="secondary"
                    icon="📞"
                    label={t('community.call', { phone: r.phone })}
                    onPress={() => void Linking.openURL(`tel:${r.phone!.replace(/[^\d+]/g, '')}`)}
                  />
                ) : null}
                {r.url ? (
                  <Button
                    variant="ghost"
                    label={t('community.visit', { site: r.url.replace(/^https?:\/\//, '') })}
                    onPress={() => void Linking.openURL(r.url!)}
                  />
                ) : null}
              </View>
            ))}
            {data.results_withheld ? (
              <Button
                variant="ghost"
                label={t('community.continueSearch')}
                onPress={() => setAckFor(query)}
              />
            ) : null}
          </Card>
        ) : null}
      </View>

      {data && !data.results_withheld ? (
        <View style={{ gap: space.sm, marginTop: space.md }}>
          {data.profiles.length === 0 && data.recipes.length === 0 ? (
            <Txt tone="muted">{t('picker.noResults', { query })}</Txt>
          ) : null}
          {data.profiles.length > 0 ? <SectionTitle>{t('community.people')}</SectionTitle> : null}
          {data.profiles.map((p) => (
            <View
              key={p.handle}
              style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
              <Avatar mediaId={p.avatar_media_id} name={p.display_name} />
              <View style={{ flex: 1 }}>
                <LinkRow
                  title={p.display_name}
                  value={`@${p.handle}${p.is_private ? ` · ${t('community.private')}` : ''}`}
                  onPress={() =>
                    router.push({
                      pathname: '/community/profile/[handle]',
                      params: { handle: p.handle },
                    })
                  }
                />
              </View>
            </View>
          ))}
          {data.recipes.length > 0 ? <SectionTitle>{t('community.recipes')}</SectionTitle> : null}
          {data.recipes.map((r) => (
            <LinkRow
              key={r.recipe_id}
              emoji={r.emoji ?? '🍽️'}
              title={r.title}
              onPress={() => router.push({ pathname: '/ugc/[id]', params: { id: r.recipe_id } })}
            />
          ))}
        </View>
      ) : null}
    </Screen>
  );
}
