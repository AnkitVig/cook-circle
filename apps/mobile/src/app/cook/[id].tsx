import type { CookConfirm, CookEventOut, CookPlan, PlanLine, UndoOut } from 'api-client';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { getIngredient } from '@/domain/catalog';
import { planDeductions, round3, scaleIngredients } from '@/domain/kitchen';
import { RECIPE_BY_ID } from '@/domain/recipes';
import type { Deduction } from '@/domain/types';
import { useConfirmCook, useLogIntake, usePreviewCook, useRecipe, useUndoCook } from '@/data/hooks';
import { useCommunityAvailable, useMyPublicProfile } from '@/data/community';
import { useCreateLeftovers, useSwitch } from '@/data/cycle2';
import { useIsAccount } from '@/features/adapters';
import { AmountRow } from '@/features/cook-row';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { useDebounced } from '@/lib/use-debounced';
import { useAppStore } from '@/store/app-store';
import { formatQty, parseAmount } from '@/ui/format';
import { Banner, ErrorState, SkeletonList } from '@/ui/kit';
import { Button, Card, EmptyState, Screen, SectionTitle, Stepper, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * "I cooked this" (FR-08): the cook confirms what was actually used. Nothing changes until
 * the kitchen update is confirmed, and cooking never logs what anyone ate (constitution I).
 */
export default function CookScreen() {
  return useIsAccount() ? <AccountCook /> : <GuestCook />;
}

// ---- Account --------------------------------------------------------------------------------------

const qty = (v: string | null, unit: string | null) =>
  v === null ? '' : formatQty(Number(v), unit ?? '');

function lineEffect(t: (k: string, o?: Record<string, unknown>) => string, line: PlanLine) {
  return t(`cook.effect_${line.outcome}`, {
    before: qty(line.before, line.unit),
    after: qty(line.after, line.unit),
  });
}

function AccountCook() {
  const { t } = useTranslation();
  const params = useLocalSearchParams<{
    id: string;
    version?: string;
    servings?: string;
    impression?: string;
    planItem?: string;
  }>();
  const servings = Math.max(1, Number(params.servings) || 1);
  const recipe = useRecipe(params.id, servings);
  const preview = usePreviewCook();
  const confirm = useConfirmCook();
  const [text, setText] = useState<Record<string, string> | null>(null);
  const [plan, setPlan] = useState<CookPlan | null>(null);
  const [shortfall, setShortfall] = useState<CookPlan | null>(null);
  const [done, setDone] = useState<CookEventOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  // One key per confirm action: a re-tap after a timeout reuses it, so the server replays
  // instead of deducting twice. Changed amounts or accept_shortfall make it a new action.
  const confirmKey = useActionKey();

  const emoji = useMemo(
    () => new Map((recipe.data?.ingredients ?? []).map((i) => [i.ingredient_id, i.emoji ?? '🥫'])),
    [recipe.data],
  );

  const used = useMemo(() => {
    if (!text) return undefined;
    const out: Record<string, string> = {};
    for (const [id, v] of Object.entries(text)) {
      const n = parseAmount(v);
      if (n !== null) out[id] = String(n);
    }
    return out;
  }, [text]);
  const invalid = !!text && Object.values(text).some((v) => parseAmount(v) === null);
  const debouncedUsed = useDebounced(used, 400);

  // Initial preview, then re-preview as amounts change (preview writes nothing).
  const base = { recipe_id: params.id, recipe_version_id: params.version ?? null, servings };
  const previewKey = JSON.stringify(debouncedUsed ?? null);
  useEffect(() => {
    if (invalid) return;
    preview.mutate(
      { ...base, used: debouncedUsed },
      {
        onSuccess: (p) => {
          setPlan(p);
          setText(
            (cur) =>
              cur ??
              Object.fromEntries(
                p.lines
                  .filter((l) => l.needed !== null && l.unit !== null)
                  .map((l) => [l.ingredient_id, String(Number(l.needed))]),
              ),
          );
        },
      },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [previewKey]);

  const submit = async (acceptShortfall: boolean) => {
    setError(null);
    const body: CookConfirm = {
      ...base,
      used,
      accept_shortfall: acceptShortfall,
      impression_id: params.impression ?? null,
      // Cooking a planned meal marks it cooked via the outbox (D-122).
      meal_plan_item_id: params.planItem ?? null,
    };
    const key = confirmKey.for(signatureOf(body));
    try {
      setDone(await confirm.mutateAsync({ body, key }));
      confirmKey.succeeded();
      setShortfall(null);
    } catch (e) {
      if (isApiError(e, 'insufficient_stock')) {
        const fresh = e.body.plan as CookPlan | undefined;
        if (fresh) {
          setShortfall(fresh);
        } else {
          // Never show the older preview as if it were current: ask the server again.
          try {
            setShortfall(await preview.mutateAsync({ ...base, used }));
          } catch {
            setError(t('cook.shortUnknown'));
          }
        }
      } else if (isApiError(e, 'request_in_progress')) {
        setError(t('cook.inProgress'));
      } else {
        setError(t('errors.saveFailed'));
      }
    }
  };

  if (done) return <AccountCookDone event={done} />;

  if (!plan) {
    return (
      <Screen edges={[]}>
        {preview.isError ? (
          <ErrorState onRetry={() => preview.mutate({ ...base, used: debouncedUsed })} />
        ) : (
          <SkeletonList count={3} height={80} />
        )}
      </Screen>
    );
  }

  if (shortfall) {
    const short = shortfall.lines.filter((l) => l.outcome === 'insufficient');
    return (
      <Screen
        edges={[]}
        footer={
          <View style={{ paddingBottom: space.sm, gap: space.sm }}>
            <Button
              label={t('cook.useWhatsLeft')}
              accessibilityHint={t('cook.useWhatsLeftHint')}
              onPress={() => submit(true)}
              disabled={confirm.isPending}
            />
            <Button
              variant="ghost"
              label={t('cook.reviewAmounts')}
              onPress={() => setShortfall(null)}
            />
          </View>
        }>
        <Txt variant="title" accessibilityRole="header">
          {t('cook.shortTitle')}
        </Txt>
        <Txt tone="muted" style={{ marginTop: space.sm, marginBottom: space.lg }}>
          {t('cook.shortBody')}
        </Txt>
        <View style={{ gap: space.sm }}>
          {short.map((l) => (
            <AmountRow
              key={l.ingredient_id}
              name={l.ingredient_name ?? ''}
              emoji={emoji.get(l.ingredient_id) ?? '🥫'}
              unit={l.unit ?? ''}
              value=""
              defaultAmount=""
              onChange={() => {}}
              editable={false}
              effectTone="caution"
              effect={t('cook.shortLine', {
                used: qty(l.used ?? l.needed, l.unit),
                before: qty(l.before, l.unit) || t('common.dash'),
              })}
            />
          ))}
        </View>
      </Screen>
    );
  }

  return (
    <Screen
      edges={[]}
      footer={
        <View style={{ paddingBottom: space.sm, gap: space.sm }}>
          {error ? (
            <Banner tone="caution" icon="⚠️">
              {error}
            </Banner>
          ) : null}
          <Button
            label={t('cook.confirm')}
            onPress={() => submit(false)}
            disabled={invalid || confirm.isPending}
          />
        </View>
      }>
      <Txt variant="heading">{`${plan.title} · ${t('common.servings', { count: servings })}`}</Txt>
      <Txt tone="muted" style={{ marginTop: space.sm, marginBottom: space.lg }}>
        {t('cook.body')}
      </Txt>
      {plan.has_shortfall ? (
        <View style={{ marginBottom: space.md }}>
          <Banner tone="caution" icon="ℹ️">
            {t('cook.shortPreview')}
          </Banner>
        </View>
      ) : null}
      <View style={{ gap: space.sm }}>
        {plan.lines.map((l) => {
          const editable = l.needed !== null && l.unit !== null;
          return (
            <AmountRow
              key={`${l.ingredient_id}:${l.position}`}
              name={l.ingredient_name ?? ''}
              emoji={emoji.get(l.ingredient_id) ?? '🥫'}
              unit={l.unit ?? ''}
              value={text?.[l.ingredient_id] ?? ''}
              defaultAmount={l.needed === null ? '' : String(Number(l.needed))}
              onChange={(v) => setText((cur) => ({ ...(cur ?? {}), [l.ingredient_id]: v }))}
              editable={editable}
              effect={editable ? lineEffect(t, l) : t('cook.toTasteLine')}
              effectTone={
                l.outcome === 'insufficient' || l.outcome === 'verify_remaining'
                  ? 'caution'
                  : 'muted'
              }
            />
          );
        })}
      </View>
    </Screen>
  );
}

function AccountCookDone({ event }: { event: CookEventOut }) {
  const { t } = useTranslation();
  const undo = useUndoCook();
  const log = useLogIntake();
  const undoKey = useActionKey();
  const logKey = useActionKey();
  const [undone, setUndone] = useState<UndoOut | null>(null);
  const [alreadyUndone, setAlreadyUndone] = useState(false);
  const [portions, setPortions] = useState(1);
  const [logged, setLogged] = useState(false);
  const changed = event.lines.filter(
    (l) => l.outcome === 'deducted' || l.outcome === 'insufficient',
  ).length;
  const verify = event.lines.filter((l) => l.outcome === 'verify_remaining');
  const remaining = Number(event.portions_remaining);

  if (undone || alreadyUndone) {
    return (
      <Screen edges={[]}>
        <EmptyState emoji="↩️" title={t('common.undo')} body={t('cook.undone')}>
          {undone && undone.dependent_intake_entries > 0 ? (
            <Banner tone="caution" icon="ℹ️">
              {t('cook.dependentIntake', { count: undone.dependent_intake_entries })}
            </Banner>
          ) : null}
          <Button label={t('common.done')} onPress={() => router.dismissAll()} />
        </EmptyState>
      </Screen>
    );
  }

  return (
    <Screen edges={[]}>
      <EmptyState
        emoji="✅"
        title={t('cook.doneTitle')}
        body={changed > 0 ? t('cook.doneBody', { count: changed }) : t('cook.doneBodyNone')}
      />
      {verify.length > 0 ? (
        <Card style={{ gap: space.xs }}>
          <Txt variant="label">{t('cook.verifyLater', { count: verify.length })}</Txt>
          {verify.map((l) => (
            <Txt key={l.ingredient_id} variant="caption" tone="caution">
              {`• ${l.ingredient_name ?? ''}`}
            </Txt>
          ))}
          <Button
            variant="ghost"
            label={t('cook.openKitchen')}
            onPress={() => {
              router.dismissAll();
              router.navigate('/kitchen');
            }}
          />
        </Card>
      ) : null}

      <SectionTitle hint={t('cook.logHint')}>{t('cook.logTitle')}</SectionTitle>
      {logged ? (
        <Banner tone="success" icon="🔒">
          {t('cook.logged')}
        </Banner>
      ) : remaining > 0 ? (
        <View style={{ gap: space.sm }}>
          <Stepper
            label={t('cook.portions')}
            value={portions}
            onChange={setPortions}
            step={0.5}
            min={0.5}
            max={remaining}
          />
          <Button
            variant="secondary"
            label={t('cook.logAction')}
            disabled={log.isPending}
            onPress={async () => {
              try {
                const body = {
                  kind: 'cook_portion' as const,
                  cook_event_id: event.cook_event_id,
                  portions: String(portions),
                };
                await log.mutateAsync({ body, key: logKey.for(signatureOf(body)) });
                logKey.succeeded();
                setLogged(true);
              } catch {
                // Banner below.
              }
            }}
          />
          {log.isError ? (
            <Banner tone="caution" icon="⚠️">
              {isApiError(log.error, 'portion_exceeds_batch')
                ? t('diary.exceedsBatch')
                : t('errors.saveFailed')}
            </Banner>
          ) : null}
        </View>
      ) : (
        <Txt tone="muted">{t('cook.noPortionsLeft')}</Txt>
      )}

      {remaining > 0 ? <KeepLeftovers cookEventId={event.cook_event_id} /> : null}
      <ShareCook cookEventId={event.cook_event_id} />

      <View style={{ gap: space.sm, marginTop: space.xl }}>
        <Button label={t('common.done')} onPress={() => router.dismissAll()} />
        <Button
          variant="ghost"
          label={t('cook.undoCook')}
          disabled={undo.isPending}
          onPress={async () => {
            try {
              setUndone(
                await undo.mutateAsync({
                  id: event.cook_event_id,
                  key: undoKey.for(event.cook_event_id),
                }),
              );
              undoKey.succeeded();
            } catch (e) {
              // Already undone (e.g. an earlier tap went through, or someone else undid it):
              // the outcome the person wanted. Data is refetched by the mutation (onSettled).
              if (isApiError(e, 'already_undone')) setAlreadyUndone(true);
            }
          }}
        />
        {undo.isError && !alreadyUndone ? (
          <Banner tone="caution" icon="⚠️">
            {t('errors.saveFailed')}
          </Banner>
        ) : null}
      </View>
    </Screen>
  );
}

/** Optional: share this cook with the community (only with a public profile, D-200). */
function ShareCook({ cookEventId }: { cookEventId: string }) {
  const { t } = useTranslation();
  const posting = useSwitch('social.posting.enabled');
  const available = useCommunityAvailable();
  const profile = useMyPublicProfile();
  if (!posting || !available || !profile.data) return null;
  return (
    <View style={{ marginTop: space.lg }}>
      <Button
        variant="secondary"
        icon="📸"
        label={t('community.shareThisCook')}
        accessibilityHint={t('community.shareCookHint')}
        onPress={() => router.push({ pathname: '/community/compose', params: { cookEventId } })}
      />
    </View>
  );
}

/** Optional: store the rest of the batch as leftovers (never touches pantry or diary, D-124). */
function KeepLeftovers({ cookEventId }: { cookEventId: string }) {
  const { t } = useTranslation();
  const enabled = useSwitch('planning.enabled');
  const create = useCreateLeftovers();
  const key = useActionKey();
  const [saved, setSaved] = useState(false);
  if (!enabled) return null;
  return (
    <View style={{ gap: space.sm }}>
      <SectionTitle hint={t('leftovers.keepHint')}>{t('leftovers.keepTitle')}</SectionTitle>
      {saved ? (
        <Banner tone="success" icon="🥡">
          {t('leftovers.kept')}
        </Banner>
      ) : (
        <Button
          variant="secondary"
          label={t('leftovers.keepAction')}
          disabled={create.isPending}
          onPress={async () => {
            const body = { cook_event_id: cookEventId };
            try {
              await create.mutateAsync({ body, key: key.for(signatureOf(body)) });
              key.succeeded();
              setSaved(true);
            } catch {
              // Banner below.
            }
          }}
        />
      )}
      {create.isError ? (
        <Banner tone="caution" icon="⚠️">
          {t('errors.saveFailed')}
        </Banner>
      ) : null}
    </View>
  );
}

// ---- Guest ----------------------------------------------------------------------------------------

function GuestCook() {
  const { t } = useTranslation();
  const { id, servings: servingsParam } = useLocalSearchParams<{ id: string; servings?: string }>();
  const recipe = RECIPE_BY_ID.get(id);
  const servings = Math.max(1, Number(servingsParam) || recipe?.servings || 1);
  const pantry = useAppStore((s) => s.pantry);
  const confirmCook = useAppStore((s) => s.confirmCook);
  const undoCook = useAppStore((s) => s.undoCook);

  const scaled = useMemo(
    () => (recipe ? scaleIngredients(recipe, servings) : []),
    [recipe, servings],
  );
  const [text, setText] = useState<Record<string, string>>(() =>
    Object.fromEntries(scaled.map((ri) => [ri.ingredientId, String(round3(ri.amount))])),
  );
  const [done, setDone] = useState<{ cookId: string; plan: Deduction[]; undone: boolean } | null>(
    null,
  );

  if (!recipe) return <EmptyState emoji="🤔" title={t('recipe.notFound')} body="" />;

  const used = Object.fromEntries(
    scaled.map((ri) => [ri.ingredientId, parseAmount(text[ri.ingredientId] ?? '')]),
  );
  const invalid = Object.values(used).some((v) => v === null);
  const plan = invalid
    ? []
    : planDeductions(recipe, servings, pantry, used as Record<string, number>);

  if (done) {
    const changed = done.plan.filter(
      (d) => d.status === 'deducted' || d.status === 'insufficient',
    ).length;
    const verify = done.plan.filter((d) => d.status === 'verify_remaining').length;
    return (
      <Screen edges={[]}>
        <EmptyState
          emoji={done.undone ? '↩️' : '✅'}
          title={done.undone ? t('common.undo') : t('cook.doneTitle')}
          body={
            done.undone
              ? t('cook.undone')
              : changed > 0
                ? t('cook.doneBody', { count: changed })
                : t('cook.doneBodyNone')
          }>
          {!done.undone && verify > 0 ? (
            <Txt tone="caution" style={{ textAlign: 'center' }}>
              {t('cook.verifyLater', { count: verify })}
            </Txt>
          ) : null}
          <Button label={t('common.done')} onPress={() => router.dismissAll()} />
          {!done.undone ? (
            <Button
              variant="secondary"
              label={t('common.undo')}
              onPress={() => {
                undoCook(done.cookId);
                setDone({ ...done, undone: true });
              }}
            />
          ) : null}
        </EmptyState>
      </Screen>
    );
  }

  const confirm = () => {
    const cookId = confirmCook(recipe.id, servings, plan);
    setDone({ cookId, plan, undone: false });
  };

  return (
    <Screen
      edges={[]}
      footer={
        <View style={{ paddingBottom: space.sm }}>
          <Button label={t('cook.confirm')} onPress={confirm} disabled={invalid} />
        </View>
      }>
      <Txt variant="heading">{`${recipe.emoji} ${recipe.name} · ${t('common.servings', { count: servings })}`}</Txt>
      <Txt tone="muted" style={{ marginTop: space.sm, marginBottom: space.lg }}>
        {t('cook.body')}
      </Txt>
      <View style={{ gap: space.sm }}>
        {scaled.map((ri) => {
          const d = plan.find((p) => p.ingredientId === ri.ingredientId);
          const ing = getIngredient(ri.ingredientId);
          const effect = d
            ? t(`cook.effect_${d.status}`, {
                before: d.before === null ? '' : formatQty(d.before, d.unit),
                after: d.after === null ? '' : formatQty(d.after, d.unit),
              })
            : '';
          return (
            <AmountRow
              key={ri.ingredientId}
              name={ing.name}
              emoji={ing.emoji}
              unit={ri.unit}
              value={text[ri.ingredientId] ?? ''}
              defaultAmount={String(round3(ri.amount))}
              onChange={(v) => setText((cur) => ({ ...cur, [ri.ingredientId]: v }))}
              effect={effect}
              effectTone={
                d?.status === 'insufficient' || d?.status === 'verify_remaining'
                  ? 'caution'
                  : 'muted'
              }
            />
          );
        })}
      </View>
    </Screen>
  );
}
