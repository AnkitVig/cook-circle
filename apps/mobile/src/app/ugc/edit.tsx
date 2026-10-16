import type { ParsedLineOut, RecipeIn } from 'api-client';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useParseLines, useSaveUserRecipe, useUserRecipe } from '@/data/community';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, SkeletonList, TextField } from '@/ui/kit';
import { Button, Card, Pill, Screen, SectionTitle, Stepper, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

const splitLines = (text: string) =>
  text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);

/**
 * Create or edit a user recipe. Ingredient lines are free text; "Check ingredients" shows how
 * each line maps to the catalog. Lines under 80% confidence are confirmed on the recipe page
 * (D-170), and nutrition stays "incomplete" until every line is mapped (T32).
 */
export default function EditUserRecipeScreen() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const existing = useUserRecipe(id);
  if (id && existing.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={2} />
      </Screen>
    );
  }
  return <Form id={id} initial={existing.data ?? null} />;
}

function Form({
  id,
  initial,
}: {
  id?: string;
  initial: {
    title: string;
    summary: string | null;
    cuisine: string;
    steps: string[];
    yield_servings: number;
    time_minutes: number;
    ingredient_lines: { original_text: string }[];
  } | null;
}) {
  const { t } = useTranslation();
  const save = useSaveUserRecipe();
  const parse = useParseLines();
  const key = useActionKey();
  const [title, setTitle] = useState(initial?.title ?? '');
  const [summary, setSummary] = useState(initial?.summary ?? '');
  const [cuisine, setCuisine] = useState(initial?.cuisine ?? 'other');
  const [servings, setServings] = useState(initial?.yield_servings ?? 2);
  const [minutes, setMinutes] = useState(initial?.time_minutes ?? 30);
  const [lines, setLines] = useState(
    (initial?.ingredient_lines ?? []).map((l) => l.original_text).join('\n'),
  );
  const [steps, setSteps] = useState((initial?.steps ?? []).join('\n'));
  const [preview, setPreview] = useState<ParsedLineOut[] | null>(null);

  const check = async () => {
    const list = splitLines(lines);
    if (list.length === 0) return;
    try {
      setPreview(await parse.mutateAsync({ lines: list }));
    } catch {
      setPreview(null);
    }
  };

  const submit = async () => {
    const body: RecipeIn = {
      title: title.trim(),
      summary: summary.trim() || null,
      cuisine: cuisine.trim() || 'other',
      yield_servings: servings,
      time_minutes: minutes,
      ingredient_lines: splitLines(lines).slice(0, 60),
      steps: splitLines(steps).slice(0, 50),
    };
    try {
      const out = await save.mutateAsync({
        id,
        body,
        key: key.for(signatureOf([id ?? null, body])),
      });
      key.succeeded();
      router.replace({ pathname: '/ugc/[id]', params: { id: (out as { id: string }).id } });
    } catch {
      // Banner below.
    }
  };

  return (
    <Screen edges={[]} contentStyle={{ gap: space.md }}>
      <TextField label={t('ugc.title')} value={title} onChangeText={setTitle} maxLength={120} />
      <TextField
        label={t('ugc.summary')}
        value={summary}
        onChangeText={setSummary}
        maxLength={500}
        multiline
      />
      <TextField
        label={t('ugc.cuisine')}
        value={cuisine}
        onChangeText={setCuisine}
        maxLength={40}
      />
      <Stepper
        label={t('recipe.servingsLabel')}
        value={servings}
        onChange={setServings}
        min={1}
        max={24}
      />
      <Stepper
        label={t('ugc.minutes')}
        value={minutes}
        onChange={setMinutes}
        step={5}
        min={5}
        max={600}
        suffix={t('ugc.min')}
      />

      <SectionTitle hint={t('ugc.linesHint')}>{t('recipe.ingredients')}</SectionTitle>
      <TextField
        label={t('ugc.linesLabel')}
        value={lines}
        onChangeText={(v) => {
          setLines(v);
          setPreview(null);
        }}
        multiline
        placeholder={t('ugc.linesPlaceholder')}
        style={{ minHeight: 140, textAlignVertical: 'top', paddingTop: space.md }}
      />
      <Button
        variant="secondary"
        label={t('ugc.check')}
        disabled={!splitLines(lines).length || parse.isPending}
        onPress={check}
      />
      {preview ? (
        <Card style={{ gap: space.sm }}>
          {preview.map((p, i) => (
            <View key={i} style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
              <View style={{ flex: 1 }}>
                <Txt variant="caption" tone="muted">
                  {p.original_text}
                </Txt>
                <Txt variant="label">{p.ingredient?.name ?? t('receipts.noMatch')}</Txt>
              </View>
              <Pill
                tone={
                  p.status === 'unmapped' ? 'neutral' : p.needs_confirmation ? 'caution' : 'success'
                }
                label={
                  p.status === 'unmapped'
                    ? t('ugc.unmapped')
                    : p.needs_confirmation
                      ? t('ugc.needsConfirm')
                      : t('ugc.matched')
                }
              />
            </View>
          ))}
          <Txt variant="caption" tone="muted">
            {t('ugc.checkNote')}
          </Txt>
        </Card>
      ) : null}

      <SectionTitle hint={t('ugc.stepsHint')}>{t('recipe.steps')}</SectionTitle>
      <TextField
        label={t('ugc.stepsLabel')}
        value={steps}
        onChangeText={setSteps}
        multiline
        style={{ minHeight: 140, textAlignVertical: 'top', paddingTop: space.md }}
      />

      {save.isError ? (
        <Banner tone="caution" icon="⚠️">
          {t('errors.saveFailed')}
        </Banner>
      ) : null}
      <Button
        label={id ? t('common.save') : t('ugc.create')}
        disabled={!title.trim() || save.isPending}
        onPress={submit}
      />
      <Txt variant="caption" tone="muted">
        {t('ugc.privateByDefault')}
      </Txt>
    </Screen>
  );
}
