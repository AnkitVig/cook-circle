import type { LotOut } from 'api-client';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, StyleSheet, Switch, Text, TextInput, View } from 'react-native';

import type { Unit } from '@/domain/types';
import { useDeleteLot, useSetLotInCache, useUpdateLot } from '@/data/hooks';
import { useKitchenItems } from '@/features/adapters';
import { kitchenItemFromLot, type KitchenItem } from '@/features/kitchen-model';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { useAppStore } from '@/store/app-store';
import { parseAmount } from '@/ui/format';
import { Banner, SkeletonList } from '@/ui/kit';
import { Button, Chip, ChipRow, Screen, Txt } from '@/ui/primitives';
import { radius, space, useTheme } from '@/ui/theme';

const GUEST_UNITS: Unit[] = ['g', 'ml', 'pcs', 'tbsp', 'tsp'];
const API_UNITS = ['g', 'ml', 'pcs', 'tbsp', 'tsp', 'cup'] as const;

export default function PantryItemScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const kitchen = useKitchenItems();
  const item = kitchen.items.find((i) => i.id === id);
  if (kitchen.loading) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={1} />
      </Screen>
    );
  }
  if (!item) return null;
  // The form keeps its edits across background refreshes; a 409 resets it explicitly.
  return <ItemForm key={item.id} item={item} account={kitchen.account} />;
}

function ItemForm({ item, account }: { item: KitchenItem; account: boolean }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const updateGuest = useAppStore((s) => s.updatePantryItem);
  const removeGuest = useAppStore((s) => s.removePantryItem);
  const updateLot = useUpdateLot();
  const deleteLot = useDeleteLot();
  const setLotInCache = useSetLotInCache();
  const saveKey = useActionKey();

  const [known, setKnown] = useState(item.quantity !== null);
  const [text, setText] = useState(item.quantity !== null ? String(item.quantity) : '');
  const [unit, setUnit] = useState<string>(item.unit);
  const [notice, setNotice] = useState<string | null>(null);
  const amount = parseAmount(text);
  const invalid = known && amount === null;
  const busy = updateLot.isPending || deleteLot.isPending;
  const units: readonly string[] = account ? API_UNITS : GUEST_UNITS;

  /** Someone else changed the lot: show the fresh state and explain (409 stale_version). */
  const handleStale = (e: unknown): boolean => {
    if (!isApiError(e, 'stale_version')) return false;
    const current = e.body.current as LotOut | undefined;
    if (current) {
      setLotInCache(current);
      const fresh = kitchenItemFromLot(current);
      setKnown(fresh.quantity !== null);
      setText(fresh.quantity !== null ? String(fresh.quantity) : '');
      setUnit(fresh.unit);
    }
    setNotice(t('kitchen.staleNotice'));
    return true;
  };

  const save = async () => {
    setNotice(null);
    if (!account) {
      updateGuest(item.id, { quantity: known ? amount : null, unit: unit as Unit });
      router.back();
      return;
    }
    try {
      const patch = {
        expected_version: item.version ?? 0,
        // Unknown stays unknown: null, never 0 (FR-03).
        quantity: known && amount !== null ? String(amount) : null,
        unit: unit as (typeof API_UNITS)[number],
      };
      // Re-tapping Save after a timeout reuses the key, so the server replays our own write
      // instead of answering 409 stale_version to it (D-158).
      await updateLot.mutateAsync({
        id: item.id,
        patch,
        key: saveKey.for(signatureOf([item.id, patch])),
      });
      saveKey.succeeded();
      router.back();
    } catch (e) {
      if (!handleStale(e)) setNotice(t('errors.saveFailed'));
    }
  };

  const doRemove = async () => {
    if (!account) {
      router.back();
      removeGuest(item.id);
      return;
    }
    try {
      await deleteLot.mutateAsync({ id: item.id, expectedVersion: item.version ?? 0 });
      router.back();
    } catch (e) {
      if (!handleStale(e)) setNotice(t('errors.saveFailed'));
    }
  };

  const remove = () =>
    Alert.alert(t('kitchen.removeConfirm', { name: item.name }), undefined, [
      { text: t('common.cancel'), style: 'cancel' },
      { text: t('common.remove'), style: 'destructive', onPress: () => void doRemove() },
    ]);

  return (
    <Screen edges={[]} contentStyle={{ gap: space.lg }}>
      <View style={styles.head}>
        <Text style={{ fontSize: 44 }} accessible={false}>
          {item.emoji}
        </Text>
        <View style={{ flex: 1 }}>
          <Txt variant="title">{item.name}</Txt>
          {item.useSoon ? (
            <Txt variant="caption" tone="caution">
              {t('kitchen.useSoonHint')}
            </Txt>
          ) : null}
        </View>
      </View>

      {notice ? (
        <Banner tone="caution" icon="ℹ️">
          {notice}
        </Banner>
      ) : null}

      <View
        style={[styles.switchRow, { backgroundColor: theme.surface, borderColor: theme.border }]}>
        <Txt variant="label" style={{ flex: 1 }}>
          {t('kitchen.knowAmount')}
        </Txt>
        <Switch
          value={known}
          onValueChange={setKnown}
          accessibilityLabel={t('kitchen.knowAmount')}
          trackColor={{ true: theme.primary, false: theme.border }}
        />
      </View>

      {known ? (
        <View style={{ gap: space.md }}>
          <TextInput
            value={text}
            onChangeText={setText}
            keyboardType="decimal-pad"
            placeholder="0"
            placeholderTextColor={theme.textMuted}
            accessibilityLabel={t('kitchen.amountLabel')}
            autoFocus={!text}
            style={[
              styles.amount,
              {
                backgroundColor: theme.surface,
                borderColor: invalid ? theme.caution : theme.border,
                color: theme.text,
              },
            ]}
          />
          {invalid ? (
            <Txt variant="caption" tone="caution">
              {t('kitchen.invalidAmount')}
            </Txt>
          ) : null}
          <Txt variant="label" tone="muted">
            {t('kitchen.unitLabel')}
          </Txt>
          <ChipRow>
            {units.map((u) => (
              <Chip
                key={u}
                mode="radio"
                label={t(`unit.${u}`)}
                selected={unit === u}
                onPress={() => setUnit(u)}
              />
            ))}
          </ChipRow>
        </View>
      ) : (
        <Txt tone="muted">{t('kitchen.unknownHint')}</Txt>
      )}

      <Button label={t('common.save')} onPress={save} disabled={invalid || busy} />
      <Button variant="danger" label={t('common.remove')} onPress={remove} disabled={busy} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  switchRow: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: 56,
    paddingHorizontal: space.lg,
    borderRadius: radius.md,
    borderWidth: 1,
  },
  amount: {
    minHeight: 56,
    borderRadius: radius.md,
    borderWidth: 1,
    paddingHorizontal: space.lg,
    fontSize: 24,
    fontWeight: '600',
  },
});
