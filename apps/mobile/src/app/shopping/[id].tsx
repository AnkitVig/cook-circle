import type { ShoppingItemOut } from 'api-client';
import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, Share, StyleSheet, Text, View } from 'react-native';

import {
  shoppingListText,
  useAddBoughtToPantry,
  useAddShoppingItem,
  useDeleteShoppingItem,
  useShoppingList,
  useUpdateShoppingItem,
} from '@/data/cycle2';
import { isApiError } from '@/lib/api-error';
import { downloadAndShare } from '@/lib/files';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { formatQty, parseAmount } from '@/ui/format';
import { Banner, ErrorState, Sheet, SkeletonList, TextField } from '@/ui/kit';
import { Button, EmptyState, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { radius, space, TOUCH, useTheme } from '@/ui/theme';

/**
 * One shopping list. Ticking is a note only; bought items reach the kitchen only through
 * the explicit "Add bought items to kitchen" action (constitution I, D-123).
 */
export default function ShoppingListScreen() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const list = useShoppingList(id);
  const update = useUpdateShoppingItem();
  const remove = useDeleteShoppingItem();
  const addItem = useAddShoppingItem();
  const toPantry = useAddBoughtToPantry();
  const addKey = useActionKey();
  const pantryKey = useActionKey();
  const [label, setLabel] = useState('');
  const [qty, setQty] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [busy, setBusy] = useState<'share' | 'pdf' | null>(null);

  if (list.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={3} height={60} />
      </Screen>
    );
  }
  if (list.isError || !list.data) {
    return (
      <Screen edges={[]}>
        <ErrorState onRetry={() => void list.refetch()} />
      </Screen>
    );
  }

  const l = list.data;
  const toBuy = l.items.filter((i) => i.kind === 'to_buy');
  const check = l.items.filter((i) => i.kind === 'check_pantry');
  const bought = l.items.filter((i) => i.checked && !i.added_to_pantry_at && i.ingredient_id);

  const toggle = (item: ShoppingItemOut) =>
    update.mutate(
      { listId: l.id, itemId: item.id, patch: { checked: !item.checked } },
      { onError: () => setNotice(t('errors.actionFailed')) },
    );

  const addManual = async () => {
    const body = {
      label: label.trim(),
      quantity: parseAmount(qty) ? String(parseAmount(qty)) : null,
    };
    if (!body.label) return;
    try {
      await addItem.mutateAsync({
        listId: l.id,
        body,
        key: addKey.for(signatureOf([l.id, body])),
      });
      addKey.succeeded();
      setLabel('');
      setQty('');
    } catch {
      setNotice(t('errors.saveFailed'));
    }
  };

  const addBought = async () => {
    const body = { items: bought.map((i) => ({ item_id: i.id })) };
    try {
      await toPantry.mutateAsync({
        listId: l.id,
        body,
        key: pantryKey.for(signatureOf([l.id, body])),
      });
      pantryKey.succeeded();
      setConfirmOpen(false);
      setNotice(t('shopping.addedToKitchen', { count: body.items.length }));
    } catch (e) {
      setConfirmOpen(false);
      setNotice(
        isApiError(e, 'already_added') ? t('shopping.alreadyAdded') : t('errors.saveFailed'),
      );
    }
  };

  const shareText = async () => {
    setBusy('share');
    try {
      await Share.share({ title: l.title, message: await shoppingListText(l.id) });
    } catch {
      setNotice(t('errors.actionFailed'));
    } finally {
      setBusy(null);
    }
  };

  const savePdf = async () => {
    setBusy('pdf');
    try {
      await downloadAndShare(
        `/v1/shopping-lists/${l.id}/export.pdf`,
        'shopping-list.pdf',
        'application/pdf',
        t('shopping.savePdf'),
      );
    } catch {
      setNotice(t('errors.actionFailed'));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Screen edges={[]} refreshing={list.isRefetching} onRefresh={() => void list.refetch()}>
      <Txt variant="title" accessibilityRole="header">
        {l.title}
      </Txt>
      <View style={{ marginTop: space.sm }}>
        <Banner icon="ℹ️">{t('shopping.tickNote')}</Banner>
      </View>
      {notice ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="ℹ️">
            {notice}
          </Banner>
        </View>
      ) : null}

      {l.items.length === 0 ? (
        <EmptyState emoji="🛒" title={t('shopping.listEmpty')} body={t('shopping.listEmptyBody')} />
      ) : null}

      {toBuy.length > 0 ? (
        <>
          <SectionTitle>{t('shopping.toBuy', { count: toBuy.length })}</SectionTitle>
          <View style={{ gap: space.sm }}>
            {toBuy.map((i) => (
              <ItemRow
                key={i.id}
                item={i}
                onToggle={() => toggle(i)}
                onDelete={() => remove.mutate({ listId: l.id, itemId: i.id })}
              />
            ))}
          </View>
        </>
      ) : null}

      {check.length > 0 ? (
        <>
          <SectionTitle hint={t('shopping.checkHint')}>
            {t('shopping.checkPantry', { count: check.length })}
          </SectionTitle>
          <View style={{ gap: space.sm }}>
            {check.map((i) => (
              <ItemRow
                key={i.id}
                item={i}
                onToggle={() => toggle(i)}
                onDelete={() => remove.mutate({ listId: l.id, itemId: i.id })}
              />
            ))}
          </View>
        </>
      ) : null}

      <SectionTitle>{t('shopping.addItem')}</SectionTitle>
      <View style={{ gap: space.sm }}>
        <TextField
          label={t('shopping.itemLabel')}
          value={label}
          onChangeText={setLabel}
          maxLength={200}
        />
        <TextField
          label={t('shopping.itemQty')}
          value={qty}
          onChangeText={setQty}
          keyboardType="decimal-pad"
          placeholder={t('common.dash')}
        />
        <Button
          variant="secondary"
          label={t('shopping.add')}
          disabled={!label.trim() || addItem.isPending}
          onPress={addManual}
        />
      </View>

      <View style={{ gap: space.sm, marginTop: space.xl }}>
        <Button
          icon="🧺"
          label={t('shopping.addBought', { count: bought.length })}
          accessibilityHint={t('shopping.addBoughtHint')}
          disabled={bought.length === 0}
          onPress={() => setConfirmOpen(true)}
        />
        <Button
          variant="secondary"
          icon="📤"
          label={t('shopping.share')}
          disabled={busy !== null}
          onPress={shareText}
        />
        <Button
          variant="secondary"
          icon="📄"
          label={t('shopping.savePdf')}
          disabled={busy !== null}
          onPress={savePdf}
        />
      </View>

      <Sheet
        visible={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        title={t('shopping.confirmTitle', { count: bought.length })}>
        <Txt tone="muted">{t('shopping.confirmBody')}</Txt>
        {bought.map((i) => (
          <Txt key={i.id}>{`• ${i.label}`}</Txt>
        ))}
        <Button
          label={t('shopping.confirmAction')}
          disabled={toPantry.isPending}
          onPress={addBought}
        />
      </Sheet>
    </Screen>
  );
}

function ItemRow({
  item,
  onToggle,
  onDelete,
}: {
  item: ShoppingItemOut;
  onToggle: () => void;
  onDelete: () => void;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const isCheck = item.kind === 'check_pantry';
  const amount = item.quantity !== null ? formatQty(Number(item.quantity), item.unit ?? '') : null;
  const added = !!item.added_to_pantry_at;
  const detail = [
    isCheck ? t('shopping.checkLine') : amount,
    added ? t('shopping.inKitchen') : null,
  ]
    .filter(Boolean)
    .join(' · ');
  return (
    <View
      style={[
        styles.row,
        {
          backgroundColor: isCheck ? theme.cautionSoft : theme.surface,
          borderColor: isCheck ? theme.caution : theme.border,
          borderStyle: isCheck ? 'dashed' : 'solid',
        },
      ]}>
      <Pressable
        accessibilityRole="checkbox"
        accessibilityState={{ checked: item.checked }}
        accessibilityLabel={[item.label, detail].filter(Boolean).join(', ')}
        accessibilityHint={t('shopping.tickHint')}
        onPress={onToggle}
        style={styles.tick}>
        <View
          style={[
            styles.box,
            {
              borderColor: item.checked ? theme.primary : theme.border,
              backgroundColor: item.checked ? theme.primary : 'transparent',
            },
          ]}>
          {item.checked ? (
            <Text style={{ color: theme.onPrimary, fontWeight: '800' }}>✓</Text>
          ) : null}
        </View>
        <View style={{ flex: 1, gap: 2 }}>
          <Txt
            variant="label"
            style={item.checked ? { textDecorationLine: 'line-through', opacity: 0.7 } : undefined}>
            {item.label}
          </Txt>
          {detail ? (
            <Txt variant="caption" tone={isCheck ? 'caution' : 'muted'}>
              {detail}
            </Txt>
          ) : null}
        </View>
      </Pressable>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={t('shopping.removeItem', { label: item.label })}
        onPress={onDelete}
        hitSlop={8}
        style={styles.del}>
        <Text style={{ color: theme.textMuted, fontSize: 20 }}>×</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    borderRadius: radius.md,
    borderWidth: 1,
    paddingLeft: space.md,
  },
  tick: { flex: 1, minHeight: 56, flexDirection: 'row', alignItems: 'center', gap: space.md },
  box: {
    width: 26,
    height: 26,
    borderRadius: 7,
    borderWidth: 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  del: { width: TOUCH, height: TOUCH, alignItems: 'center', justifyContent: 'center' },
});
