import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { useCreateCircle } from '@/data/social-circle';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, TextField } from '@/ui/kit';
import { Button, Screen, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** Name a circle, then invite people on the next screen (spec 020 FR-007). */
export default function NewCircleScreen() {
  const { t } = useTranslation();
  const create = useCreateCircle();
  const key = useActionKey();
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    const v = { name: name.trim(), description: description.trim() || null };
    if (!v.name) return;
    setError(null);
    try {
      const c = await create.mutateAsync({ ...v, key: key.for(signatureOf(v)) });
      key.succeeded();
      router.replace({ pathname: '/circles/[id]/invite', params: { id: c.id } });
    } catch (e) {
      setError(
        isApiError(e, 'name_not_allowed') ? t('circles.nameNotAllowed') : t('errors.saveFailed'),
      );
    }
  };

  return (
    <Screen edges={[]} contentStyle={{ gap: space.sm }}>
      <Txt tone="muted">{t('circles.newIntro')}</Txt>
      <TextField
        label={t('circles.name')}
        hint={t('circles.nameHint')}
        value={name}
        onChangeText={setName}
        maxLength={60}
      />
      <TextField
        label={t('circles.description')}
        value={description}
        onChangeText={setDescription}
        maxLength={280}
        multiline
      />
      {error ? (
        <Banner tone="caution" icon="⚠️">
          {error}
        </Banner>
      ) : null}
      <Button
        label={t('circles.create')}
        disabled={!name.trim() || create.isPending}
        onPress={submit}
      />
    </Screen>
  );
}
