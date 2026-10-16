import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { AcceptInvite } from '@/features/accept-invite';
import { TextField } from '@/ui/kit';
import { Screen } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** Join with the human-readable code (e.g. KITCHEN-4F7Q) when the link can't be used. */
export default function JoinScreen() {
  const { t } = useTranslation();
  const [code, setCode] = useState('');
  const clean = code.trim().toUpperCase();
  return (
    <Screen edges={[]} contentStyle={{ gap: space.lg }}>
      <TextField
        label={t('household.codeField')}
        value={code}
        onChangeText={setCode}
        autoCapitalize="characters"
        autoCorrect={false}
        placeholder="KITCHEN-4F7Q"
      />
      <AcceptInvite code={clean.length >= 4 ? clean : undefined} />
    </Screen>
  );
}
