import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useSwitch } from '@/data/cycle2';
import {
  uploadPhoto,
  useCommunityAvailable,
  useCreatePost,
  useMyPublicProfile,
} from '@/data/community';
import { useCookEvents, useHousehold } from '@/data/hooks';
import { pickPhoto } from '@/features/photo-pick';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, SkeletonList, TextField, ToggleRow } from '@/ui/kit';
import {
  Button,
  Card,
  Chip,
  ChipRow,
  EmptyState,
  OptionCard,
  Screen,
  SectionTitle,
  Segmented,
  Txt,
} from '@/ui/primitives';
import { radius, space } from '@/ui/theme';

/**
 * Share a cook (E12-T03, gap 8). Macros are off by default; when on, the post shows the
 * recipe's per-serving estimate, never what anyone ate. Photos are checked before anyone
 * sees them. Tagged household members must accept before their name appears.
 */
export default function ComposeScreen() {
  const { t } = useTranslation();
  const params = useLocalSearchParams<{ cookEventId?: string; kind?: string }>();
  const available = useCommunityAvailable();
  const [kind, setKind] = useState<'cook' | 'update'>(params.kind === 'update' ? 'update' : 'cook');
  const foodUpdate = kind === 'update';
  const posting = useSwitch('social.posting.enabled');
  const profile = useMyPublicProfile();
  const cooks = useCookEvents(30);
  const household = useHousehold();
  const create = useCreatePost();
  const key = useActionKey();
  const [cookId, setCookId] = useState<string | null>(params.cookEventId ?? null);
  const [caption, setCaption] = useState('');
  const [visibility, setVisibility] = useState<'followers' | 'public'>('followers');
  const [showMacros, setShowMacros] = useState(false);
  const [photo, setPhoto] = useState<{ uri: string; id: string | null; state: string } | null>(
    null,
  );
  const [tags, setTags] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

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
  if (profile.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={1} />
      </Screen>
    );
  }
  if (!profile.data) {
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

  const recent = (cooks.data ?? []).filter((c) => c.status === 'confirmed');
  const selectedCook = recent.find((cook) => cook.id === cookId);
  const ready = foodUpdate ? caption.trim().length > 0 : !!selectedCook;
  // Only household members with a public profile can be tagged (D-163); ids come from the
  // household roster, which never includes anyone's diary or targets.
  const taggable = (household.data?.members ?? []).filter((m) => !m.is_me);

  const addPhoto = async (source: 'camera' | 'library') => {
    setError(null);
    const picked = await pickPhoto(source, [4, 3]);
    if (!picked.ok) {
      if (picked.reason === 'too_large') setError(t('receipts.tooLarge'));
      if (picked.reason.startsWith('denied')) setError(t('community.cameraDenied'));
      return;
    }
    setPhoto({ uri: picked.photo.uri, id: null, state: 'uploading' });
    try {
      const id = await uploadPhoto('post', picked.photo.bytes, picked.photo.contentType, {
        onState: (s) => setPhoto((p) => (p ? { ...p, state: s } : p)),
      });
      setPhoto({ uri: picked.photo.uri, id, state: 'ready' });
    } catch (e) {
      const reason = (e as Error).message;
      setPhoto(null);
      setError(
        reason === 'blocked'
          ? t('community.photoBlocked')
          : reason === 'timeout'
            ? t('community.photoPending')
            : t('community.photoFailed'),
      );
    }
  };

  const submit = async () => {
    if (!ready || create.isPending || (photo !== null && photo.state !== 'ready')) return;
    setError(null);
    const body = {
      cook_event_id: foodUpdate ? null : (selectedCook?.id ?? null),
      caption: caption.trim() || null,
      visibility: foodUpdate ? ('followers' as const) : visibility,
      show_macros: !foodUpdate && showMacros,
      media_ids: photo?.id ? [photo.id] : [],
      tag_user_ids: foodUpdate ? [] : tags,
    };
    try {
      const post = (await create.mutateAsync({ body, key: key.for(signatureOf(body)) })) as {
        id?: string;
      };
      key.succeeded();
      if (post?.id) router.replace({ pathname: '/community/post/[id]', params: { id: post.id } });
      else router.back();
    } catch (e) {
      setError(
        isApiError(e, 'not_a_member')
          ? t('community.notMember')
          : isApiError(e, 'cook_undone')
            ? t('diary.cookUndone')
            : isApiError(e, 'invalid_media')
              ? t('community.photoFailed')
              : isApiError(e, 'public_profile_required')
                ? t('community.needProfile')
                : t('errors.saveFailed'),
      );
    }
  };

  return (
    <Screen edges={[]} contentStyle={{ gap: space.sm }}>
      <Card style={{ gap: space.sm }}>
        <Txt variant="heading" accessibilityRole="header">
          {t('community.newPostTitle')}
        </Txt>
        <Segmented<'cook' | 'update'>
          value={kind}
          onChange={setKind}
          options={[
            { value: 'cook', label: t('community.kindCook') },
            { value: 'update', label: t('community.kindUpdate') },
          ]}
        />
        <Txt tone="muted">
          {t(foodUpdate ? 'community.foodUpdatePrivacy' : 'community.cookPostPrivacy')}
        </Txt>
      </Card>
      {!foodUpdate ? (
        <>
          <SectionTitle>{t('community.whichCook')}</SectionTitle>
          {cooks.isPending ? (
            <SkeletonList count={2} height={60} />
          ) : recent.length === 0 ? (
            <Txt tone="muted">{t('community.noCooksToShare')}</Txt>
          ) : (
            <View accessibilityRole="radiogroup" style={{ gap: space.sm }}>
              {recent.slice(0, 10).map((c) => (
                <OptionCard
                  key={c.id}
                  emoji={c.emoji ?? '🍲'}
                  title={c.title}
                  description={new Date(c.cooked_at).toLocaleDateString(undefined, {
                    dateStyle: 'medium',
                  })}
                  selected={cookId === c.id}
                  onPress={() => setCookId(c.id)}
                />
              ))}
            </View>
          )}
        </>
      ) : null}
      <SectionTitle hint={t('community.photosChecked')}>{t('community.photo')}</SectionTitle>
      {photo ? (
        <View style={{ gap: space.sm }}>
          <Image
            source={{ uri: photo.uri }}
            style={{ width: '100%', aspectRatio: 4 / 3, borderRadius: radius.md }}
            accessible
            accessibilityLabel={t('community.yourPhoto')}
          />
          <Txt variant="caption" tone="muted" accessibilityLiveRegion="polite">
            {photo.state === 'ready' ? t('community.photoReady') : t('community.photoChecking')}
          </Txt>
          <Button
            variant="ghost"
            label={t('community.removePhoto')}
            onPress={() => setPhoto(null)}
          />
        </View>
      ) : (
        <View style={{ flexDirection: 'row', gap: space.sm }}>
          <Button
            variant="secondary"
            icon="📷"
            label={t('community.takePhoto')}
            onPress={() => addPhoto('camera')}
            style={{ flex: 1 }}
          />
          <Button
            variant="secondary"
            icon="🖼️"
            label={t('community.choosePhoto')}
            onPress={() => addPhoto('library')}
            style={{ flex: 1 }}
          />
        </View>
      )}

      <TextField
        label={t(foodUpdate ? 'community.foodUpdateCaption' : 'community.caption')}
        value={caption}
        onChangeText={setCaption}
        maxLength={500}
        multiline
        hint={t('community.captionHint', { count: 500 - caption.length })}
      />

      {foodUpdate ? (
        <Card style={{ gap: space.xs }}>
          <Txt variant="label">{t('community.visFollowers')}</Txt>
          <Txt variant="caption" tone="muted">
            {t('community.foodUpdateAudience')}
          </Txt>
        </Card>
      ) : (
        <>
          <SectionTitle>{t('community.whoCanSee')}</SectionTitle>
          <Segmented<'followers' | 'public'>
            value={visibility}
            onChange={setVisibility}
            options={[
              { value: 'followers', label: t('community.visFollowers') },
              { value: 'public', label: t('community.visPublic') },
            ]}
          />

          <ToggleRow
            title={t('community.showMacros')}
            description={t('community.showMacrosDesc')}
            value={showMacros}
            onChange={setShowMacros}
          />

          {taggable.length > 0 ? (
            <>
              <SectionTitle hint={t('community.tagHint')}>{t('community.tagPeople')}</SectionTitle>
              <ChipRow>
                {taggable.map((m) => (
                  <Chip
                    key={m.user_id}
                    label={m.display_name ?? t('household.unnamed')}
                    selected={tags.includes(m.user_id)}
                    onPress={() =>
                      setTags((cur) =>
                        cur.includes(m.user_id)
                          ? cur.filter((x) => x !== m.user_id)
                          : [...cur, m.user_id],
                      )
                    }
                  />
                ))}
              </ChipRow>
            </>
          ) : null}
        </>
      )}
      {error ? (
        <Banner tone="caution" icon="⚠️">
          {error}
        </Banner>
      ) : null}
      <Button
        label={t('community.post')}
        disabled={!ready || create.isPending || (photo !== null && photo.state !== 'ready')}
        onPress={submit}
        style={{ marginTop: space.md }}
      />
    </Screen>
  );
}
