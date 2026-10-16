import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, View } from 'react-native';

import {
  uploadPhoto,
  useHandleCheck,
  useLeaveCommunity,
  useMyPublicProfile,
  useSaveMyProfile,
} from '@/data/community';
import { Avatar } from '@/features/avatar';
import { HANDLE_RE, normalizeHandle } from '@/features/community-model';
import { pickPhoto } from '@/features/photo-pick';
import { isApiError } from '@/lib/api-error';
import { useDebounced } from '@/lib/use-debounced';
import { Banner, SkeletonList, TextField, ToggleRow } from '@/ui/kit';
import { Button, Screen, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * Opt in to the community (E12-T01, gap 9). Nothing from the household, kitchen or diary is
 * copied into a public profile.
 */
export default function ProfileSetupScreen() {
  const mine = useMyPublicProfile();
  if (mine.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={1} />
      </Screen>
    );
  }
  return <SetupForm existing={mine.data ?? null} />;
}

function SetupForm({
  existing,
}: {
  existing: {
    handle: string;
    display_name: string;
    bio: string | null;
    avatar_media_id: string | null;
    is_private: boolean;
  } | null;
}) {
  const { t } = useTranslation();
  const save = useSaveMyProfile();
  const leave = useLeaveCommunity();
  const [handleText, setHandleText] = useState(existing?.handle ?? '');
  const [name, setName] = useState(existing?.display_name ?? '');
  const [bio, setBio] = useState(existing?.bio ?? '');
  const [isPrivate, setPrivate] = useState(existing?.is_private ?? false);
  const [avatar, setAvatar] = useState<string | null>(existing?.avatar_media_id ?? null);
  const [avatarState, setAvatarState] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handle = normalizeHandle(handleText);
  const changedHandle = handle !== existing?.handle;
  const debounced = useDebounced(changedHandle && HANDLE_RE.test(handle) ? handle : '', 400);
  const check = useHandleCheck(debounced);
  const formatOk = HANDLE_RE.test(handle);
  const available = !changedHandle || (check.data?.handle === handle && check.data.available);

  const chooseAvatar = async (source: 'camera' | 'library') => {
    setError(null);
    const picked = await pickPhoto(source, [1, 1]);
    if (!picked.ok) {
      if (picked.reason === 'too_large') setError(t('receipts.tooLarge'));
      if (picked.reason.startsWith('denied')) setError(t('community.cameraDenied'));
      return;
    }
    setAvatarState('uploading');
    try {
      const id = await uploadPhoto('avatar', picked.photo.bytes, picked.photo.contentType, {
        onState: setAvatarState,
      });
      setAvatar(id);
      setAvatarState(null);
    } catch (e) {
      setAvatarState(null);
      const reason = (e as Error).message;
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
    setError(null);
    try {
      await save.mutateAsync({
        create: !existing,
        body: {
          ...(existing ? (changedHandle ? { handle } : {}) : { handle }),
          display_name: name.trim(),
          bio: bio.trim() || null,
          avatar_media_id: avatar,
          is_private: isPrivate,
        },
      });
      router.back();
    } catch (e) {
      setError(
        isApiError(e, 'handle_unavailable') || isApiError(e, 'invalid_handle')
          ? t('community.handleUnavailable')
          : isApiError(e, 'handle_change_too_soon') || isApiError(e, 'handle_locked')
            ? t('community.handleTooSoon')
            : t('errors.saveFailed'),
      );
    }
  };

  const confirmLeave = () =>
    Alert.alert(t('community.leaveTitle'), t('community.leaveBody'), [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('community.leave'),
        style: 'destructive',
        onPress: () => leave.mutate(undefined, { onSuccess: () => router.back() }),
      },
    ]);

  const handleHint = !formatOk
    ? t('community.handleFormat')
    : changedHandle && check.isPending
      ? t('community.handleChecking')
      : changedHandle && check.data && !check.data.available
        ? t('community.handleUnavailable')
        : changedHandle && check.data?.available
          ? t('community.handleAvailable')
          : undefined;

  return (
    <Screen edges={[]} contentStyle={{ gap: space.md }}>
      <Banner icon="🔒">{t('community.setupPrivacy')}</Banner>

      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md }}>
        <Avatar mediaId={avatar} name={name || handle || '?'} size={72} />
        <View style={{ flex: 1, gap: space.xs }}>
          <Button
            variant="secondary"
            label={avatarState ? t('community.photoChecking') : t('community.choosePhoto')}
            disabled={!!avatarState}
            onPress={() => chooseAvatar('library')}
          />
          <Button
            variant="ghost"
            label={t('community.takePhoto')}
            disabled={!!avatarState}
            onPress={() => chooseAvatar('camera')}
          />
        </View>
      </View>
      <Txt variant="caption" tone="muted">
        {t('community.photosChecked')}
      </Txt>

      <TextField
        label={t('community.handle')}
        value={handleText}
        onChangeText={setHandleText}
        autoCapitalize="none"
        autoCorrect={false}
        maxLength={25}
        error={
          handleText && (!formatOk || (changedHandle && check.data && !check.data.available))
            ? handleHint
            : null
        }
        hint={handleHint}
      />
      <TextField
        label={t('community.displayName')}
        value={name}
        onChangeText={setName}
        maxLength={50}
      />
      <TextField
        label={t('community.bio')}
        value={bio}
        onChangeText={setBio}
        maxLength={280}
        multiline
        hint={t('community.bioHint')}
      />
      <ToggleRow
        title={t('community.privateAccount')}
        description={t('community.privateAccountDesc')}
        value={isPrivate}
        onChange={setPrivate}
      />
      {error ? (
        <Banner tone="caution" icon="⚠️">
          {error}
        </Banner>
      ) : null}
      <Button
        label={existing ? t('common.save') : t('community.createProfile')}
        disabled={!formatOk || !available || !name.trim() || save.isPending || !!avatarState}
        onPress={submit}
      />
      {existing ? (
        <Button variant="danger" label={t('community.leave')} onPress={confirmLeave} />
      ) : null}
    </Screen>
  );
}
