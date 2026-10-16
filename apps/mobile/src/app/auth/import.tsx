import { searchIngredients } from 'api-client';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Text, View } from 'react-native';

import { getIngredient } from '@/domain/catalog';
import {
  useAddPantryItems,
  useMe,
  useUpdateHousehold,
  useUpdatePreferences,
  useUpdateProfile,
  useUpdateTargets,
} from '@/data/hooks';
import { buildImportPlan, resolveMatches, type ImportPlan } from '@/features/guest-import';
import { unwrap } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { useAppStore } from '@/store/app-store';
import { useSessionStore } from '@/store/session-store';
import { Banner } from '@/ui/kit';
import { Button, Card, Screen, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * One-time offer to bring guest data into the new account (E02-T07, D-093, D-151).
 * After a successful import the device copy is cleared; "Not now" keeps it on the device.
 */
export default function ImportScreen() {
  const { t } = useTranslation();
  const guest = useAppStore();
  const markOffered = useSessionStore((s) => s.markImportOffered);
  const me = useMe();
  const putPrefs = useUpdatePreferences();
  const putTargets = useUpdateTargets();
  const patchHousehold = useUpdateHousehold();
  const addItems = useAddPantryItems();
  const patchProfile = useUpdateProfile();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [done, setDone] = useState<ImportPlan | null>(null);
  // A retry after a partial failure resumes: finished steps are skipped and the pantry add
  // reuses its key, so quantities can never be added twice (D-158).
  const [plan, setPlan] = useState<ImportPlan | null>(null);
  const [completed, setCompleted] = useState<Set<string>>(() => new Set());
  const addKey = useActionKey();

  const runImport = async () => {
    setBusy(true);
    setFailed(false);
    const finished = new Set(completed);
    const step = async (name: string, run: () => Promise<unknown>) => {
      if (finished.has(name)) return;
      await run();
      finished.add(name);
      setCompleted(new Set(finished));
    };
    try {
      let current = plan;
      if (!current) {
        const locals = [...new Set(guest.pantry.map((p) => p.ingredientId))].map(getIngredient);
        const matches = await resolveMatches(locals, (q) =>
          unwrap(searchIngredients({ query: { q, limit: 10 } })),
        );
        current = buildImportPlan(guest, getIngredient, matches, me.data?.preferences ?? null);
        setPlan(current);
      }
      const p = current;
      await step('prefs', () => putPrefs.mutateAsync(p.preferences));
      await step('targets', () => putTargets.mutateAsync(p.targets));
      if (me.data?.household.my_role === 'owner') {
        await step('household', () =>
          patchHousehold.mutateAsync({ defaultServings: p.householdSize }).catch(() => {}),
        );
      }
      if (p.items.length > 0) {
        await step('pantry', async () => {
          await addItems.mutateAsync({ items: p.items, key: addKey.for(signatureOf(p.items)) });
          addKey.succeeded();
        });
      }
      await step('onboarded', () => patchProfile.mutateAsync({ onboarded: true }));
      markOffered();
      guest.resetAll();
      setDone(p);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  const notNow = () => {
    markOffered();
    router.replace('/');
  };

  if (done) {
    return (
      <Screen
        edges={['top']}
        footer={
          <View style={{ paddingBottom: space.sm }}>
            <Button label={t('common.continue')} onPress={() => router.replace('/')} />
          </View>
        }>
        <Text
          style={{ fontSize: 56, textAlign: 'center', marginTop: space.xxl }}
          accessible={false}>
          ✅
        </Text>
        <Txt variant="title" accessibilityRole="header" style={{ textAlign: 'center' }}>
          {t('import.doneTitle')}
        </Txt>
        <Txt tone="muted" style={{ textAlign: 'center', marginTop: space.sm }}>
          {t('import.doneBody', { count: done.items.length })}
        </Txt>
        {done.unmatched.length > 0 ? (
          <Card style={{ marginTop: space.xl, gap: space.xs }}>
            <Txt variant="label">{t('import.skippedTitle', { count: done.unmatched.length })}</Txt>
            <Txt variant="caption" tone="muted">
              {done.unmatched.join(', ')}
            </Txt>
            <Txt variant="caption" tone="muted">
              {t('import.skippedHint')}
            </Txt>
          </Card>
        ) : null}
      </Screen>
    );
  }

  return (
    <Screen
      edges={['top']}
      footer={
        <View style={{ paddingBottom: space.sm, gap: space.sm }}>
          <Button
            label={busy ? t('import.importing') : t('import.import')}
            onPress={runImport}
            disabled={busy}
          />
          <Button variant="ghost" label={t('import.notNow')} onPress={notNow} disabled={busy} />
        </View>
      }>
      <Text style={{ fontSize: 56, textAlign: 'center', marginTop: space.xxl }} accessible={false}>
        📦
      </Text>
      <Txt variant="title" accessibilityRole="header" style={{ textAlign: 'center' }}>
        {t('import.title')}
      </Txt>
      <Txt tone="muted" style={{ textAlign: 'center', marginTop: space.sm }}>
        {t('import.body')}
      </Txt>
      <Card style={{ marginTop: space.xl, gap: space.xs }}>
        <Txt>{`• ${t('import.itemPrefs')}`}</Txt>
        <Txt>{`• ${t('import.itemTargets')}`}</Txt>
        <Txt>{`• ${t('import.itemPantry', { count: guest.pantry.length })}`}</Txt>
      </Card>
      <Txt variant="caption" tone="muted" style={{ marginTop: space.md }}>
        {t('import.note')}
      </Txt>
      {failed ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {t('import.failed')}
          </Banner>
        </View>
      ) : null}
    </Screen>
  );
}
