import type { LineOut } from 'api-client';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, View } from 'react-native';

import {
  useConfirmLine,
  useDeleteUserRecipe,
  useRemix,
  useSetTier,
  useUserRecipe,
} from '@/data/community';
import { IngredientSearchField, type PickedIngredient } from '@/features/ingredient-search';
import { SafetyMenu } from '@/features/safety-menu';
import { isApiError } from '@/lib/api-error';
import { displayWithUnit } from '@/lib/nutrition-format';
import { useActionKey } from '@/lib/use-action-key';
import { formatQty } from '@/ui/format';
import { Banner, ErrorState, Sheet, SkeletonList } from '@/ui/kit';
import {
  Button,
  Card,
  EmptyState,
  OptionCard,
  Pill,
  Screen,
  SectionTitle,
  Txt,
} from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * A user recipe (E13): lines and how they map, nutrition status, who can see it (tiers),
 * remix with attribution, delete. Report/block/mute on anyone else's recipe.
 */
export default function UserRecipeScreen() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const recipe = useUserRecipe(id);
  const setTier = useSetTier();
  const remix = useRemix();
  const del = useDeleteUserRecipe();
  const remixKey = useActionKey();
  const [confirming, setConfirming] = useState<LineOut | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  if (recipe.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={2} />
      </Screen>
    );
  }
  if (recipe.isError || !recipe.data) {
    return (
      <Screen edges={[]}>
        {isApiError(recipe.error, 404) ? (
          <EmptyState emoji="🤔" title={t('recipe.notFound')} body={t('recipe.notFoundBody')} />
        ) : (
          <ErrorState onRetry={() => void recipe.refetch()} />
        )}
      </Screen>
    );
  }

  const r = recipe.data;
  const n = r.nutrition;

  const chooseTier = async (tier: 0 | 1 | 2) => {
    setNotice(null);
    try {
      await setTier.mutateAsync({ recipeId: r.id, tier });
    } catch (e) {
      setNotice(
        isApiError(e, 'tier_checks_failed')
          ? t('ugc.checksFailed')
          : isApiError(e, 'under_review')
            ? t('ugc.underReview')
            : isApiError(e, 'public_profile_required')
              ? t('community.needProfile')
              : t('errors.saveFailed'),
      );
    }
  };

  const doRemix = async () => {
    try {
      const out = await remix.mutateAsync({ recipeId: r.id, key: remixKey.for(r.id) });
      remixKey.succeeded();
      router.replace({ pathname: '/ugc/[id]', params: { id: (out as { id: string }).id } });
    } catch {
      setNotice(t('errors.saveFailed'));
    }
  };

  const confirmDelete = () =>
    Alert.alert(t('ugc.deleteTitle'), t('ugc.deleteBody'), [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('common.delete'),
        style: 'destructive',
        onPress: () =>
          del.mutate(
            { recipeId: r.id },
            { onSuccess: () => router.back(), onError: () => setNotice(t('errors.saveFailed')) },
          ),
      },
    ]);

  return (
    <Screen edges={[]} refreshing={recipe.isRefetching} onRefresh={() => void recipe.refetch()}>
      <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: space.sm }}>
        <View style={{ flex: 1, gap: 2 }}>
          <Txt variant="title" accessibilityRole="header">
            {r.title}
          </Txt>
          <Txt tone="muted">
            {[
              r.author ? `@${r.author.handle}` : null,
              t('common.minutes', { count: r.time_minutes }),
              t('common.servings', { count: r.yield_servings }),
            ]
              .filter(Boolean)
              .join(' · ')}
          </Txt>
        </View>
        {!r.is_mine ? (
          <SafetyMenu
            target="recipe"
            targetId={r.id}
            handle={r.author?.handle}
            label={t('ugc.recipeBy', { title: r.title })}
          />
        ) : null}
      </View>
      <View style={{ flexDirection: 'row', gap: space.sm, marginTop: space.sm, flexWrap: 'wrap' }}>
        <Pill tone="primary" label={r.visibility_label || t(`ugc.tier_${r.trust_tier}`)} />
        {r.moderation_state === 'held_for_review' ? (
          <Pill tone="neutral" label={t('community.heldForReview')} />
        ) : null}
      </View>
      {r.remixed_from ? (
        <Txt variant="caption" tone="muted" style={{ marginTop: space.sm }}>
          {r.remixed_from.removed
            ? t('ugc.originalRemoved')
            : t('ugc.remixedFrom', {
                title: r.remixed_from.title ?? '',
                handle: r.remixed_from.author?.handle ?? '',
              })}
        </Txt>
      ) : null}
      {r.summary ? <Txt style={{ marginTop: space.md }}>{r.summary}</Txt> : null}
      {notice ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="ℹ️">
            {notice}
          </Banner>
        </View>
      ) : null}

      <SectionTitle>{t('recipe.ingredients')}</SectionTitle>
      <Card style={{ gap: space.sm }}>
        {r.ingredient_lines.map((l) => (
          <View key={l.id} style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
            <View style={{ flex: 1 }}>
              <Txt variant="label">{l.original_text}</Txt>
              <Txt variant="caption" tone="muted">
                {l.ingredient
                  ? [l.ingredient.name, l.amount ? formatQty(Number(l.amount), l.unit ?? '') : null]
                      .filter(Boolean)
                      .join(' · ')
                  : t('receipts.noMatch')}
              </Txt>
            </View>
            {r.is_mine && (l.needs_confirmation || l.status === 'unmapped') ? (
              <Button
                variant="secondary"
                label={t('ugc.confirm')}
                accessibilityLabel={t('ugc.confirmLabel', { text: l.original_text })}
                onPress={() => setConfirming(l)}
              />
            ) : (
              <Pill
                tone={l.status === 'unmapped' ? 'neutral' : 'success'}
                label={l.status === 'unmapped' ? t('ugc.unmapped') : t('ugc.matched')}
              />
            )}
          </View>
        ))}
      </Card>

      <SectionTitle>{`${t('recipe.nutrition')} (${t('recipe.estimate')})`}</SectionTitle>
      <Card style={{ gap: space.xs }}>
        {n.status === 'complete' ? (
          <Txt>
            {[
              displayWithUnit('energy_kcal', n.energy_kcal),
              `${t('recipe.protein')} ${displayWithUnit('protein_g', n.protein_g)}`,
              `${t('recipe.carbs')} ${displayWithUnit('carb_g', n.carb_g)}`,
              `${t('recipe.fat')} ${displayWithUnit('fat_g', n.fat_g)}`,
            ].join(' · ')}
          </Txt>
        ) : (
          <Txt tone="muted">{t('ugc.nutritionIncompleteBody')}</Txt>
        )}
        <Txt variant="caption" tone="muted">
          {n.label}
        </Txt>
      </Card>

      {r.steps.length > 0 ? (
        <>
          <SectionTitle>{t('recipe.steps')}</SectionTitle>
          {r.steps.map((s, i) => (
            <Txt key={i} style={{ marginBottom: space.sm }}>{`${i + 1}. ${s}`}</Txt>
          ))}
        </>
      ) : null}

      {r.is_mine ? (
        <>
          <SectionTitle hint={t('ugc.tierHint')}>{t('ugc.whoCanSee')}</SectionTitle>
          <View accessibilityRole="radiogroup" style={{ gap: space.sm }}>
            {([0, 1, 2] as const).map((tier) => (
              <OptionCard
                key={tier}
                title={t(`ugc.tier_${tier}`)}
                description={t(`ugc.tierDesc_${tier}`)}
                selected={r.trust_tier === tier || (tier === 2 && r.trust_tier === 3)}
                onPress={() => void chooseTier(tier)}
              />
            ))}
          </View>
          {r.checks && r.checks.status !== 'none' ? (
            <Card style={{ gap: space.xs, marginTop: space.sm }}>
              <Txt variant="label">{t(`ugc.checks_${r.checks.status}`)}</Txt>
              {r.checks.failed.map((f) => (
                <Txt key={f} variant="caption" tone="caution">
                  {`• ${t(`ugc.fail_${f}`, { defaultValue: f })}`}
                </Txt>
              ))}
            </Card>
          ) : null}
          <View style={{ gap: space.sm, marginTop: space.xl }}>
            <Button
              variant="secondary"
              label={t('common.edit')}
              onPress={() => router.push({ pathname: '/ugc/edit', params: { id: r.id } })}
            />
            <Button variant="danger" label={t('ugc.delete')} onPress={confirmDelete} />
          </View>
        </>
      ) : (
        <Button
          variant="secondary"
          icon="🔁"
          label={t('ugc.remix')}
          accessibilityHint={t('ugc.remixHint')}
          disabled={remix.isPending}
          onPress={doRemix}
          style={{ marginTop: space.xl }}
        />
      )}

      {confirming ? (
        <ConfirmLineSheet recipeId={r.id} line={confirming} onClose={() => setConfirming(null)} />
      ) : null}
    </Screen>
  );
}

function ConfirmLineSheet({
  recipeId,
  line,
  onClose,
}: {
  recipeId: string;
  line: LineOut;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const confirm = useConfirmLine();
  const [ingredient, setIngredient] = useState<PickedIngredient | null>(line.ingredient ?? null);
  return (
    <Sheet visible onClose={onClose} title={t('ugc.confirmTitle')}>
      <Txt variant="caption" tone="muted">
        {t('receipts.receiptText', { text: line.original_text })}
      </Txt>
      {line.ingredient ? (
        <Txt variant="caption">
          {t('ugc.suggested', {
            name: line.ingredient.name,
            value: Math.round(Number(line.confidence) * 100),
          })}
        </Txt>
      ) : null}
      <IngredientSearchField
        initialQuery={line.ingredient?.name ?? ''}
        selected={ingredient}
        onSelect={setIngredient}
      />
      {confirm.isError ? (
        <Banner tone="caution" icon="⚠️">
          {t('errors.saveFailed')}
        </Banner>
      ) : null}
      <Button
        label={t('ugc.confirm')}
        disabled={!ingredient || confirm.isPending}
        onPress={() =>
          ingredient &&
          confirm.mutate(
            {
              recipeId,
              lineId: line.id,
              ingredientId: ingredient.id,
              amount: line.amount,
              unit: line.unit,
            },
            { onSuccess: onClose },
          )
        }
      />
    </Sheet>
  );
}
