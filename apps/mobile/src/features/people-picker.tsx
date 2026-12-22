import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useChatProfile } from '@/data/chat';
import { HANDLE_RE, normalizeHandle } from '@/features/community-model';
import { useDebounced } from '@/lib/use-debounced';
import { TextField } from '@/ui/kit';
import { Button, Chip, ChipRow, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

export type Picked = { userId: string; name: string; handle: string };

/**
 * Find people to invite by their @handle (spec 020 FR-008). Only people who follow you can be
 * invited; the server checks again, this only explains it up front.
 */
export function PeoplePicker({
  selected,
  onChange,
  max = 50,
}: {
  selected: Picked[];
  onChange: (p: Picked[]) => void;
  max?: number;
}) {
  const { t } = useTranslation();
  const [text, setText] = useState('');
  const handle = normalizeHandle(useDebounced(text, 400));
  const lookup = useChatProfile(HANDLE_RE.test(handle) ? handle : null);
  const found = lookup.data;
  const canInvite = !!found && found.relationship.follows_me && !found.relationship.blocked;
  const already = !!found && selected.some((p) => p.userId === found.id);

  return (
    <View style={{ gap: space.sm }}>
      <TextField
        label={t('share.findByHandle')}
        hint={t('share.findByHandleHint')}
        value={text}
        onChangeText={setText}
        autoCapitalize="none"
        autoCorrect={false}
      />
      {found && !found.relationship.is_me ? (
        canInvite ? (
          <Button
            variant="secondary"
            icon={already ? '✓' : '➕'}
            label={
              already
                ? t('share.added', { name: found.display_name })
                : t('share.addPerson', { name: found.display_name })
            }
            disabled={already || selected.length >= max}
            onPress={() => {
              onChange([
                ...selected,
                { userId: found.id, name: found.display_name, handle: found.handle },
              ]);
              setText('');
            }}
          />
        ) : (
          <Txt tone="muted">{t('share.mustFollowYou', { name: found.display_name })}</Txt>
        )
      ) : HANDLE_RE.test(handle) && lookup.isError ? (
        <Txt tone="muted">{t('share.noOneFound')}</Txt>
      ) : null}
      {selected.length > 0 ? (
        <ChipRow>
          {selected.map((p) => (
            <Chip
              key={p.userId}
              label={t('share.removePerson', { name: p.name })}
              selected
              onPress={() => onChange(selected.filter((x) => x.userId !== p.userId))}
            />
          ))}
        </ChipRow>
      ) : null}
    </View>
  );
}
