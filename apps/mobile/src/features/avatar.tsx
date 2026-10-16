import { Image } from 'expo-image';
import { useState } from 'react';
import { Text, View } from 'react-native';

import { publicMediaUrl } from '@/data/community';
import { useTheme } from '@/ui/theme';

/** Round avatar from a published media id, falling back to the initial. Decorative. */
export function Avatar({
  mediaId,
  name,
  size = 40,
}: {
  mediaId: string | null | undefined;
  name: string;
  size?: number;
}) {
  const t = useTheme();
  const [failed, setFailed] = useState(false);
  const style = { width: size, height: size, borderRadius: size / 2 };
  if (mediaId && !failed) {
    return (
      <Image
        source={{ uri: publicMediaUrl(mediaId, 320) }}
        style={style}
        accessible={false}
        onError={() => setFailed(true)}
      />
    );
  }
  return (
    <View
      accessible={false}
      style={[
        style,
        { backgroundColor: t.primarySoft, alignItems: 'center', justifyContent: 'center' },
      ]}>
      <Text style={{ color: t.primary, fontWeight: '800', fontSize: size * 0.42 }}>
        {(name.trim()[0] ?? '?').toUpperCase()}
      </Text>
    </View>
  );
}
