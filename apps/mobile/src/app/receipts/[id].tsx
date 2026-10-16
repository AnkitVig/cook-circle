import type { ReceiptLineOut } from 'api-client';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Alert, View } from 'react-native';

import {
  useAcceptReceipt,
  useAddReceiptLine,
  useDeleteReceipt,
  useReceipt,
  useUpdateReceiptLine,
} from '@/data/cycle2';
import { IngredientSearchField, type PickedIngredient } from '@/features/ingredient-search';
import { isApiError } from '@/lib/api-error';
import { useActionKey } from '@/lib/use-action-key';
import { formatQty, parseAmount } from '@/ui/format';
import { Banner, ErrorState, Sheet, SkeletonList, TextField } from '@/ui/kit';
import { Button, Card, Chip, ChipRow, Pill, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space, useTheme } from '@/ui/theme';

const UNITS = ['g', 'ml', 'pcs', 'tbsp', 'tsp', 'cup'] as const;
type Unit = (typeof UNITS)[number];

/** Review every proposed line; only accepted (or edited) lines reach the kitchen (D-126). */
export default function ReceiptScreen() {
  const { t } = useTranslation();
  const theme = useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const receipt = useReceipt(id);
  const updateLine = useUpdateReceiptLine();
  const addLine = useAddReceiptLine();
  const accept = useAcceptReceipt();
  const remove = useDeleteReceipt();
  const acceptKey = useActionKey();
  const [editing, setEditing] = useState<ReceiptLineOut | 'new' | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [added, setAdded] = useState<number | null>(null);

  if (receipt.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={3} height={70} />
      </Screen>
    );
  }
  if (receipt.isError || !receipt.data) {
    return (
      <Screen edges={[]}>
        <ErrorState onRetry={() => void receipt.refetch()} />
      </Screen>
    );
  }

  const r = receipt.data;
  const done = r.status === 'completed';
  const acceptedLines = r.lines.filter((l) => l.status === 'accepted' || l.status === 'edited');
  const unreviewed = r.lines.filter((l) => l.status === 'proposed').length;

  const setStatus = (line: ReceiptLineOut, status: 'accepted' | 'rejected') =>
    updateLine.mutate(
      { receiptId: r.id, lineId: line.id, patch: { status } },
      { onError: () => setNotice(t('errors.actionFailed')) },
    );

  const doAccept = async () => {
    setNotice(null);
    try {
      const out = await accept.mutateAsync({ receiptId: r.id, key: acceptKey.for(r.id) });
      acceptKey.succeeded();
      setAdded(out.added_lots.length);
    } catch (e) {
      setNotice(
        isApiError(e, 'lines_unreviewed')
          ? t('receipts.reviewAll')
          : isApiError(e, 'already_accepted')
            ? t('receipts.alreadyAccepted')
            : isApiError(e, 'still_processing')
              ? t('receipts.stillProcessing')
              : t('errors.saveFailed'),
      );
    }
  };

  const confirmDelete = () =>
    Alert.alert(t('receipts.deleteTitle'), t('receipts.deleteBody'), [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('common.delete'),
        style: 'destructive',
        onPress: async () => {
          try {
            await remove.mutateAsync({ receiptId: r.id });
            router.back();
          } catch {
            setNotice(t('errors.saveFailed'));
          }
        },
      },
    ]);

  return (
    <Screen edges={[]} refreshing={receipt.isRefetching} onRefresh={() => void receipt.refetch()}>
      <Banner icon="🔒">{t('receipts.privacy')}</Banner>
      <View style={{ marginTop: space.md, flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
        <Pill tone={done ? 'success' : 'neutral'} label={t(`receipts.status_${r.status}`)} />
        {!r.image_available ? <Pill tone="neutral" label={t('receipts.imageDeleted')} /> : null}
      </View>
      {notice ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="ℹ️">
            {notice}
          </Banner>
        </View>
      ) : null}
      {added !== null ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="success" icon="🧺">
            {t('receipts.added', { count: added })}
          </Banner>
        </View>
      ) : null}

      {r.status === 'processing' ? (
        <Card style={{ alignItems: 'center', gap: space.sm, marginTop: space.lg }}>
          <ActivityIndicator color={theme.primary} accessibilityLabel={t('receipts.reading')} />
          <Txt accessibilityLiveRegion="polite">{t('receipts.reading')}</Txt>
          <Txt variant="caption" tone="muted">
            {t('receipts.readingHint')}
          </Txt>
        </Card>
      ) : null}
      {r.status === 'needs_manual_entry' ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="✍️">
            {t('receipts.manualNeeded')}
          </Banner>
        </View>
      ) : null}

      {r.lines.length > 0 ? (
        <>
          <SectionTitle hint={t('receipts.reviewHint')}>
            {t('receipts.lines', { count: r.lines.length })}
          </SectionTitle>
          <View style={{ gap: space.sm }}>
            {r.lines.map((line) => (
              <LineCard
                key={line.id}
                line={line}
                locked={done}
                onAccept={() => setStatus(line, 'accepted')}
                onReject={() => setStatus(line, 'rejected')}
                onEdit={() => setEditing(line)}
              />
            ))}
          </View>
        </>
      ) : null}

      {!done && r.status !== 'processing' ? (
        <View style={{ gap: space.sm, marginTop: space.xl }}>
          <Button
            variant="secondary"
            label={t('receipts.addLine')}
            onPress={() => setEditing('new')}
          />
          <Button
            icon="🧺"
            label={t('receipts.accept', { count: acceptedLines.length })}
            accessibilityHint={t('receipts.acceptHint')}
            disabled={acceptedLines.length === 0 || unreviewed > 0 || accept.isPending}
            onPress={doAccept}
          />
          {unreviewed > 0 ? (
            <Txt variant="caption" tone="muted">
              {t('receipts.unreviewed', { count: unreviewed })}
            </Txt>
          ) : null}
        </View>
      ) : null}

      <Button
        variant="danger"
        label={t('receipts.delete')}
        onPress={confirmDelete}
        style={{ marginTop: space.xl }}
      />

      {editing ? (
        <LineEditor
          receiptId={r.id}
          line={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSave={async (ingredient, quantity, unit) => {
            try {
              if (editing === 'new') {
                if (!ingredient) return;
                await addLine.mutateAsync({
                  receiptId: r.id,
                  body: { ingredient_id: ingredient.id, quantity, unit },
                });
              } else {
                await updateLine.mutateAsync({
                  receiptId: r.id,
                  lineId: editing.id,
                  patch: {
                    ingredient_id: ingredient?.id ?? null,
                    quantity,
                    unit,
                    status: 'accepted',
                  },
                });
              }
              setEditing(null);
            } catch {
              setNotice(t('errors.saveFailed'));
              setEditing(null);
            }
          }}
        />
      ) : null}
    </Screen>
  );
}

function LineCard({
  line,
  locked,
  onAccept,
  onReject,
  onEdit,
}: {
  line: ReceiptLineOut;
  locked: boolean;
  onAccept: () => void;
  onReject: () => void;
  onEdit: () => void;
}) {
  const { t } = useTranslation();
  const ingredient = line.ingredient ?? line.proposed_ingredient;
  const confidence = line.confidence !== null ? Math.round(Number(line.confidence) * 100) : null;
  const amount =
    line.quantity !== null
      ? formatQty(Number(line.quantity), line.unit ?? '')
      : t('kitchen.amountUnknown');
  const tone =
    line.status === 'accepted' || line.status === 'edited'
      ? 'success'
      : line.status === 'rejected'
        ? 'neutral'
        : 'caution';
  return (
    <Card style={{ gap: space.sm, opacity: line.status === 'rejected' ? 0.6 : 1 }}>
      <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: space.sm }}>
        <View style={{ flex: 1, gap: 2 }}>
          <Txt variant="caption" tone="muted">
            {t('receipts.receiptText', { text: line.raw_text })}
          </Txt>
          <Txt variant="label">{ingredient ? ingredient.name : t('receipts.noMatch')}</Txt>
          <Txt variant="caption" tone="muted">
            {[
              amount,
              !line.ingredient && confidence !== null
                ? t('receipts.confidence', { value: confidence })
                : null,
            ]
              .filter(Boolean)
              .join(' · ')}
          </Txt>
        </View>
        <Pill tone={tone} label={t(`receipts.line_${line.status}`)} />
      </View>
      {!locked ? (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
          <Button
            variant="secondary"
            label={t('receipts.acceptLine')}
            accessibilityLabel={t('receipts.acceptLineLabel', { text: line.raw_text })}
            disabled={!ingredient || line.status === 'accepted'}
            onPress={onAccept}
          />
          <Button
            variant="ghost"
            label={t('common.edit')}
            accessibilityLabel={t('receipts.editLineLabel', { text: line.raw_text })}
            onPress={onEdit}
          />
          <Button
            variant="ghost"
            label={t('receipts.rejectLine')}
            accessibilityLabel={t('receipts.rejectLineLabel', { text: line.raw_text })}
            disabled={line.status === 'rejected'}
            onPress={onReject}
          />
        </View>
      ) : null}
    </Card>
  );
}

function LineEditor({
  line,
  onClose,
  onSave,
}: {
  receiptId: string;
  line: ReceiptLineOut | null;
  onClose: () => void;
  onSave: (ingredient: PickedIngredient | null, quantity: string | null, unit: Unit | null) => void;
}) {
  const { t } = useTranslation();
  const current = line?.ingredient ?? line?.proposed_ingredient ?? null;
  const [ingredient, setIngredient] = useState<PickedIngredient | null>(current);
  const [qty, setQty] = useState(line?.quantity ? String(Number(line.quantity)) : '');
  const [unit, setUnit] = useState<Unit | null>((line?.unit as Unit | null) ?? null);
  const parsed = parseAmount(qty);
  const invalid = qty.trim() !== '' && (parsed === null || parsed <= 0);
  return (
    <Sheet visible onClose={onClose} title={line ? t('receipts.editLine') : t('receipts.addLine')}>
      {line ? (
        <Txt variant="caption" tone="muted">
          {t('receipts.receiptText', { text: line.raw_text })}
        </Txt>
      ) : null}
      <IngredientSearchField
        initialQuery={current?.name ?? ''}
        selected={ingredient}
        onSelect={setIngredient}
      />
      <TextField
        label={t('kitchen.amountLabel')}
        value={qty}
        onChangeText={setQty}
        keyboardType="decimal-pad"
        placeholder={t('common.dash')}
        hint={t('receipts.amountHint')}
        error={invalid ? t('kitchen.invalidAmount') : null}
      />
      <View accessibilityRole="radiogroup">
        <ChipRow>
          {UNITS.map((u) => (
            <Chip
              key={u}
              mode="radio"
              label={t(`unit.${u}`)}
              selected={unit === u}
              onPress={() => setUnit(unit === u ? null : u)}
            />
          ))}
        </ChipRow>
      </View>
      <Button
        label={t('common.save')}
        disabled={!ingredient || invalid}
        onPress={() => onSave(ingredient, parsed ? String(parsed) : null, parsed ? unit : null)}
      />
    </Sheet>
  );
}
