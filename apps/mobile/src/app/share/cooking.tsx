import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useMealPlan } from '@/data/cycle2';
import { useCommunityAvailable, useCreatePost } from '@/data/community';
import { AudiencePicker } from '@/features/audience-picker';
import {
  addDish,
  canShare,
  cardBody,
  MAX_DISHES,
  removeDish,
  suggestionsFromPlan,
  type Audience,
  type CardWhen,
  type Dish,
} from '@/features/cooking-card';
import { thisWeek } from '@/features/week';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, TextField, ToggleRow } from '@/ui/kit';
import {
  Button,
  Card,
  EmptyState,
  Pill,
  Screen,
  SectionTitle,
  Segmented,
  Txt,
} from '@/ui/primitives';
import { space } from '@/ui/theme';

const localDay = (d = new Date()) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

/**
 * "What I'm cooking tonight / this week" (spec 020 US1, FR-002..FR-004, T53). The plan suggests
 * dishes; the cook removes, adds or types their own, picks who sees it, and taps Share. The card
 * says what's planned, never that anyone ate it, and leaves feeds after 24 h / 7 d unless kept.
 */
export default function CookingCardScreen() {
  const { t } = useTranslation();
  const params = useLocalSearchParams<{ when?: string }>();
  const available = useCommunityAvailable();
  const [when, setWhen] = useState<CardWhen>(params.when === 'week' ? 'week' : 'tonight');
  const plan = useMealPlan(thisWeek());
  const create = useCreatePost();
  const key = useActionKey();
  // The user's edits per choice; until they edit, the plan's suggestions are shown.
  const [edited, setEdited] = useState<Record<CardWhen, Dish[] | null>>({
    tonight: null,
    week: null,
  });
  const [typed, setTyped] = useState('');
  const [caption, setCaption] = useState('');
  const [keep, setKeep] = useState(false);
  const [audience, setAudience] = useState<Audience>({ visibility: 'followers' });
  const [error, setError] = useState<string | null>(null);

  const suggestions = suggestionsFromPlan(plan.data?.items ?? [], when, localDay());

  const dishes = edited[when] ?? suggestions;
  const setDishes = (fn: (cur: Dish[]) => Dish[]) =>
    setEdited((e) => ({ ...e, [when]: fn(e[when] ?? suggestions) }));

  if (!available) {
    return (
      <Screen edges={[]}>
        <EmptyState
          emoji="🍳"
          title={t('community.postingOffTitle')}
          body={t('community.postingOffBody')}
        />
      </Screen>
    );
  }

  const add = () => {
    setDishes((d) => addDish(d, typed));
    setTyped('');
  };

  const submit = async () => {
    if (!canShare(dishes) || create.isPending) return;
    setError(null);
    const body = cardBody(when, dishes, caption, keep, audience);
    try {
      const post = (await create.mutateAsync({ body, key: key.for(signatureOf(body)) })) as {
        id?: string;
      };
      key.succeeded();
      if (post?.id) router.replace({ pathname: '/community/post/[id]', params: { id: post.id } });
      else router.back();
    } catch (e) {
      setError(
        isApiError(e, 'not_circle_member')
          ? t('share.notInCircle')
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
          {t('share.cookingTitle')}
        </Txt>
        <Segmented<CardWhen>
          value={when}
          onChange={setWhen}
          options={[
            { value: 'tonight', label: t('share.tonight') },
            { value: 'week', label: t('share.thisWeek') },
          ]}
        />
        <Txt tone="muted">{t('share.cookingPrivacy')}</Txt>
      </Card>

      <SectionTitle hint={t('share.dishesHint', { max: MAX_DISHES })}>
        {t('share.dishes')}
      </SectionTitle>
      {suggestions.length > 0 ? (
        <Txt variant="caption" tone="muted">
          {t('share.fromYourPlan')}
        </Txt>
      ) : !plan.isPending ? (
        <Txt variant="caption" tone="muted">
          {t('share.noPlanYet')}
        </Txt>
      ) : null}
      <View style={{ gap: space.sm }}>
        {dishes.map((d, i) => (
          <Card
            key={`${d.label}-${i}`}
            style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
            <Txt style={{ flex: 1 }}>{`🍲 ${d.label}`}</Txt>
            {d.recipeId ? <Pill tone="neutral" label={t('share.planned')} /> : null}
            <Button
              variant="ghost"
              label={t('common.remove')}
              accessibilityLabel={t('share.removeDish', { name: d.label })}
              onPress={() => setDishes((cur) => removeDish(cur, i))}
            />
          </Card>
        ))}
      </View>
      <TextField
        label={t('share.addDish')}
        value={typed}
        onChangeText={setTyped}
        maxLength={80}
        returnKeyType="done"
        onSubmitEditing={add}
      />
      <Button
        variant="secondary"
        icon="➕"
        label={t('share.addDishAction')}
        disabled={!typed.trim() || dishes.length >= MAX_DISHES}
        onPress={add}
      />

      <TextField
        label={t('share.note')}
        value={caption}
        onChangeText={setCaption}
        maxLength={500}
        multiline
      />

      <SectionTitle>{t('community.whoCanSee')}</SectionTitle>
      <AudiencePicker value={audience} onChange={setAudience} />

      <ToggleRow
        title={t('share.keepOnProfile')}
        description={t(when === 'tonight' ? 'share.expiresTonight' : 'share.expiresWeek')}
        value={keep}
        onChange={setKeep}
      />

      {error ? (
        <Banner tone="caution" icon="⚠️">
          {error}
        </Banner>
      ) : null}
      <Button
        label={t('share.shareAction')}
        disabled={!canShare(dishes) || create.isPending}
        onPress={submit}
        style={{ marginTop: space.md }}
      />
    </Screen>
  );
}
