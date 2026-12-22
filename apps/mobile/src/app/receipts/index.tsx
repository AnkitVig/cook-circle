import { File } from 'expo-file-system';
import * as ImagePicker from 'expo-image-picker';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Linking, View } from 'react-native';

import { useReceipts, useSwitch, useUploadReceipt } from '@/data/cycle2';
import { isApiError } from '@/lib/api-error';
import { Banner, ErrorState, LinkRow, SkeletonList } from '@/ui/kit';
import { Button, EmptyState, Screen, SectionTitle } from '@/ui/primitives';
import { space } from '@/ui/theme';

const MAX_BYTES = 10 * 1024 * 1024;

/**
 * Receipt import (C2-B, D-126..D-128). Only shown when `receipts.import.enabled` is on.
 * Receipts are private to the person who uploads them; only accepted lines become
 * household kitchen items. Photos are deleted after 30 days.
 */
export default function ReceiptsScreen() {
  const { t } = useTranslation();
  const enabled = useSwitch('receipts.import.enabled');
  const receipts = useReceipts(enabled);
  const upload = useUploadReceipt();
  const [notice, setNotice] = useState<{ text: string; settings?: boolean } | null>(null);

  if (!enabled) {
    return (
      <Screen edges={[]}>
        <EmptyState
          emoji="🧾"
          title={t('receipts.unavailableTitle')}
          body={t('receipts.unavailableBody')}
        />
      </Screen>
    );
  }

  const pick = async (source: 'camera' | 'library') => {
    setNotice(null);
    // Permission is asked only now, when the person chose to take a photo. The system photo
    // picker needs no library permission.
    if (source === 'camera') {
      const perm = await ImagePicker.requestCameraPermissionsAsync();
      if (!perm.granted) {
        setNotice({ text: t('receipts.cameraDenied'), settings: !perm.canAskAgain });
        return;
      }
    }
    const options: ImagePicker.ImagePickerOptions = {
      mediaTypes: ['images'],
      quality: 0.8,
      exif: false,
    };
    const result =
      source === 'camera'
        ? await ImagePicker.launchCameraAsync(options)
        : await ImagePicker.launchImageLibraryAsync(options);
    if (result.canceled || !result.assets[0]) return;
    const asset = result.assets[0];
    try {
      const file = new File(asset.uri);
      if (file.size > MAX_BYTES) {
        setNotice({ text: t('receipts.tooLarge') });
        return;
      }
      const bytes = await file.bytes();
      const out = await upload.mutateAsync({
        bytes,
        contentType: asset.mimeType ?? 'image/jpeg',
      });
      router.push({ pathname: '/receipts/[id]', params: { id: out.id } });
    } catch (e) {
      setNotice({
        text: isApiError(e, 'duplicate_receipt')
          ? t('receipts.duplicate')
          : isApiError(e, 'too_large')
            ? t('receipts.tooLarge')
            : isApiError(e, 'unsupported_image')
              ? t('receipts.unsupported')
              : t('receipts.uploadFailed'),
      });
    }
  };

  return (
    <Screen edges={[]} refreshing={receipts.isRefetching} onRefresh={() => void receipts.refetch()}>
      <Banner icon="🔒">{t('receipts.privacy')}</Banner>
      {notice ? (
        <View style={{ marginTop: space.md, gap: space.sm }}>
          <Banner tone="caution" icon="⚠️">
            {notice.text}
          </Banner>
          {notice.settings ? (
            <Button
              variant="ghost"
              label={t('receipts.openSettings')}
              onPress={() => Linking.openSettings()}
            />
          ) : null}
        </View>
      ) : null}

      <View style={{ gap: space.sm, marginTop: space.lg }}>
        <Button
          icon="📷"
          label={upload.isPending ? t('receipts.uploading') : t('receipts.takePhoto')}
          accessibilityHint={t('receipts.cameraPurpose')}
          disabled={upload.isPending}
          onPress={() => pick('camera')}
        />
        <Button
          variant="secondary"
          icon="🖼️"
          label={t('receipts.choosePhoto')}
          disabled={upload.isPending}
          onPress={() => pick('library')}
        />
      </View>

      <SectionTitle>{t('receipts.recent')}</SectionTitle>
      {receipts.isPending ? (
        <SkeletonList count={2} height={60} />
      ) : receipts.isError ? (
        <ErrorState onRetry={() => void receipts.refetch()} />
      ) : (receipts.data ?? []).length === 0 ? (
        <EmptyState emoji="🧾" title={t('receipts.emptyTitle')} body={t('receipts.emptyBody')} />
      ) : (
        <View style={{ gap: space.sm }}>
          {(receipts.data ?? []).map((r) => (
            <LinkRow
              key={r.id}
              emoji="🧾"
              title={new Date(r.created_at).toLocaleDateString(undefined, { dateStyle: 'medium' })}
              value={`${t(`receipts.status_${r.status}`)} · ${t('receipts.lines', { count: r.line_count })}`}
              onPress={() => router.push({ pathname: '/receipts/[id]', params: { id: r.id } })}
            />
          ))}
        </View>
      )}
    </Screen>
  );
}
