import { File } from 'expo-file-system';
import * as ImagePicker from 'expo-image-picker';

export type PickedPhoto = { bytes: Uint8Array; contentType: string; uri: string };
export type PickResult =
  | { ok: true; photo: PickedPhoto }
  | { ok: false; reason: 'cancelled' | 'denied' | 'denied_forever' | 'too_large' };

const MAX_BYTES = 10 * 1024 * 1024;

/**
 * Picks or takes one photo. Camera permission is requested only at this moment (D-185); the
 * system photo picker needs no library permission. EXIF (incl. location) is not requested.
 */
export async function pickPhoto(
  source: 'camera' | 'library',
  aspect?: [number, number],
): Promise<PickResult> {
  if (source === 'camera') {
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) return { ok: false, reason: perm.canAskAgain ? 'denied' : 'denied_forever' };
  }
  const options: ImagePicker.ImagePickerOptions = {
    mediaTypes: ['images'],
    quality: 0.8,
    exif: false,
    allowsEditing: !!aspect,
    aspect,
  };
  const result =
    source === 'camera'
      ? await ImagePicker.launchCameraAsync(options)
      : await ImagePicker.launchImageLibraryAsync(options);
  if (result.canceled || !result.assets[0]) return { ok: false, reason: 'cancelled' };
  const asset = result.assets[0];
  const file = new File(asset.uri);
  if (file.size > MAX_BYTES) return { ok: false, reason: 'too_large' };
  return {
    ok: true,
    photo: {
      bytes: await file.bytes(),
      contentType: asset.mimeType ?? 'image/jpeg',
      uri: asset.uri,
    },
  };
}
