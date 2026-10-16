import { CameraView, useCameraPermissions } from 'expo-camera';
import { router, useLocalSearchParams } from 'expo-router';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Linking, StyleSheet, View } from 'react-native';

import { useBarcode, useSwitch } from '@/data/cycle2';
import { useAddPantryItems, useLogIntake } from '@/data/hooks';
import { barcodeEntry, BARCODE_CORE, cleanGtin } from '@/features/barcode-model';
import { localDate } from '@/features/diary-format';
import { IngredientSearchField, type PickedIngredient } from '@/features/ingredient-search';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { displayWithUnit } from '@/lib/nutrition-format';
import { useActionKey } from '@/lib/use-action-key';
import { parseAmount } from '@/ui/format';
import { Banner, ErrorState, SkeletonList, TextField } from '@/ui/kit';
import { Button, Card, EmptyState, Screen, SectionTitle, Segmented, Txt } from '@/ui/primitives';
import { radius, space } from '@/ui/theme';

const LABEL: Record<string, string> = {
  energy_kcal: 'recipe.calories',
  protein_g: 'recipe.protein',
  carb_g: 'recipe.carbs',
  fat_g: 'recipe.fat',
};

/**
 * Barcode lookup (C2-A, D-125). Only when `barcode.lookup.enabled` is on. Camera permission
 * is asked only when the person starts scanning; typing the number is always an option.
 * Values are per 100 g / 100 ml from Open Food Facts; unknown stays "—".
 */
export default function BarcodeScreen() {
  const { t } = useTranslation();
  const { date } = useLocalSearchParams<{ date?: string }>();
  const enabled = useSwitch('barcode.lookup.enabled');
  const [permission, requestPermission] = useCameraPermissions();
  const [scanning, setScanning] = useState(false);
  const [typed, setTyped] = useState('');
  const [gtin, setGtin] = useState<string | null>(null);
  const handled = useRef(false);
  const food = useBarcode(gtin);

  if (!enabled) {
    return (
      <Screen edges={[]}>
        <EmptyState
          emoji="🏷️"
          title={t('barcode.unavailableTitle')}
          body={t('barcode.unavailableBody')}
        />
      </Screen>
    );
  }

  const startScan = async () => {
    const perm = permission?.granted ? permission : await requestPermission();
    if (perm.granted) {
      handled.current = false;
      setScanning(true);
    }
  };

  if (gtin) {
    if (food.isPending) {
      return (
        <Screen edges={[]}>
          <SkeletonList count={2} />
        </Screen>
      );
    }
    if (food.isError || !food.data) {
      const notFound = isApiError(food.error, 'product_not_found');
      return (
        <Screen edges={[]}>
          {notFound || isApiError(food.error, 'invalid_gtin') ? (
            <EmptyState
              emoji="🔎"
              title={notFound ? t('barcode.notFound') : t('barcode.invalid')}
              body={t('barcode.manualFallback')}
            />
          ) : (
            <ErrorState body={t('barcode.lookupFailed')} onRetry={() => void food.refetch()} />
          )}
          <Button
            variant="secondary"
            label={t('barcode.scanAnother')}
            onPress={() => setGtin(null)}
            style={{ marginTop: space.md }}
          />
        </Screen>
      );
    }
    return <ProductView food={food.data} date={date} onScanAnother={() => setGtin(null)} />;
  }

  return (
    <Screen edges={[]}>
      {scanning ? (
        <View style={styles.cameraWrap}>
          <CameraView
            style={StyleSheet.absoluteFill}
            facing="back"
            accessibilityLabel={t('barcode.cameraLabel')}
            barcodeScannerSettings={{ barcodeTypes: ['ean13', 'ean8', 'upc_a', 'upc_e'] }}
            onBarcodeScanned={(r) => {
              if (handled.current) return;
              const code = cleanGtin(r.data);
              if (!code) return;
              handled.current = true;
              setScanning(false);
              setGtin(code);
            }}
          />
        </View>
      ) : (
        <Button
          icon="📷"
          label={t('barcode.scan')}
          accessibilityHint={t('barcode.cameraPurpose')}
          onPress={startScan}
        />
      )}
      {scanning ? (
        <Button
          variant="ghost"
          label={t('barcode.stopScan')}
          onPress={() => setScanning(false)}
          style={{ marginTop: space.sm }}
        />
      ) : null}
      {permission && !permission.granted && !permission.canAskAgain ? (
        <View style={{ marginTop: space.md, gap: space.sm }}>
          <Banner tone="caution" icon="📷">
            {t('barcode.cameraDenied')}
          </Banner>
          <Button
            variant="ghost"
            label={t('receipts.openSettings')}
            onPress={() => Linking.openSettings()}
          />
        </View>
      ) : null}

      <SectionTitle hint={t('barcode.typeHint')}>{t('barcode.typeTitle')}</SectionTitle>
      <View style={{ gap: space.sm }}>
        <TextField
          label={t('barcode.number')}
          value={typed}
          onChangeText={setTyped}
          keyboardType="number-pad"
          maxLength={18}
          error={typed && !cleanGtin(typed) ? t('barcode.invalid') : null}
        />
        <Button
          variant="secondary"
          label={t('barcode.lookUp')}
          disabled={!cleanGtin(typed)}
          onPress={() => setGtin(cleanGtin(typed))}
        />
      </View>
    </Screen>
  );
}

function ProductView({
  food,
  date,
  onScanAnother,
}: {
  food: NonNullable<ReturnType<typeof useBarcode>['data']>;
  date?: string;
  onScanAnother: () => void;
}) {
  const { t } = useTranslation();
  const baseUnit = food.serving.unit ?? 'g';
  const [amountText, setAmountText] = useState(
    food.serving.quantity ? String(Number(food.serving.quantity)) : '100',
  );
  const [target, setTarget] = useState<'diary' | 'kitchen'>('diary');
  const [ingredient, setIngredient] = useState<PickedIngredient | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const log = useLogIntake();
  const addItems = useAddPantryItems();
  const logKey = useActionKey();
  const addKey = useActionKey();
  const amount = parseAmount(amountText);
  const valid = amount !== null && amount > 0;
  const name = [food.brand, food.product_name].filter(Boolean).join(' ') || t('barcode.unnamed');

  const logIt = async () => {
    if (!valid) return;
    const body = {
      ...barcodeEntry(food, amount, baseUnit, t('barcode.unnamed')),
      local_date: date ?? localDate(),
    };
    try {
      await log.mutateAsync({ body, key: logKey.for(signatureOf(body)) });
      logKey.succeeded();
      setDone(t('barcode.logged'));
    } catch {
      // Banner below.
    }
  };

  const addIt = async () => {
    if (!valid || !ingredient) return;
    const items = [
      { ingredient_id: ingredient.id, quantity: String(amount), unit: baseUnit, new_lot: true },
    ];
    try {
      await addItems.mutateAsync({ items, key: addKey.for(signatureOf(items)) });
      addKey.succeeded();
      setDone(t('barcode.added', { name: ingredient.name }));
    } catch {
      // Banner below.
    }
  };

  return (
    <Screen edges={[]}>
      <Card style={{ gap: space.xs }}>
        <Txt variant="heading" accessibilityRole="header">
          {name}
        </Txt>
        {food.serving.description ? (
          <Txt variant="caption" tone="muted">
            {t('barcode.serving', { serving: food.serving.description })}
          </Txt>
        ) : null}
        <Txt variant="caption" tone="muted">
          {food.attribution}
        </Txt>
      </Card>

      <SectionTitle hint={t('barcode.per100Hint')}>
        {t('barcode.per100', { unit: baseUnit })}
      </SectionTitle>
      <Card style={{ gap: space.xs }}>
        {BARCODE_CORE.map((code) => {
          const value = displayWithUnit(code, food.nutrients_per_100g[code]);
          return (
            <View
              key={code}
              accessible
              accessibilityLabel={`${t(LABEL[code])}: ${value === '—' ? t('recipe.unknown') : value}`}
              style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
              <Txt>{t(LABEL[code])}</Txt>
              <Txt tone="muted">{value}</Txt>
            </View>
          );
        })}
      </Card>

      {done ? (
        <View style={{ marginTop: space.lg, gap: space.sm }}>
          <Banner tone="success" icon="✅">
            {done}
          </Banner>
          <Button label={t('common.done')} onPress={() => router.back()} />
          <Button variant="ghost" label={t('barcode.scanAnother')} onPress={onScanAnother} />
        </View>
      ) : (
        <>
          <SectionTitle>{t('barcode.what')}</SectionTitle>
          <Segmented<'diary' | 'kitchen'>
            value={target}
            onChange={setTarget}
            options={[
              { value: 'diary', label: t('barcode.toDiary') },
              { value: 'kitchen', label: t('barcode.toKitchen') },
            ]}
          />
          <View style={{ marginTop: space.md, gap: space.sm }}>
            <TextField
              label={t('barcode.amount', { unit: baseUnit })}
              value={amountText}
              onChangeText={setAmountText}
              keyboardType="decimal-pad"
              error={!valid ? t('kitchen.invalidAmount') : null}
            />
            {target === 'diary' ? (
              <>
                <Txt variant="caption" tone="muted">
                  {t('barcode.diaryHint')}
                </Txt>
                <Button
                  label={t('diary.addEntry')}
                  disabled={!valid || log.isPending}
                  onPress={logIt}
                />
              </>
            ) : (
              <>
                <Txt variant="caption" tone="muted">
                  {t('barcode.kitchenHint')}
                </Txt>
                <IngredientSearchField
                  initialQuery={food.product_name ?? ''}
                  selected={ingredient}
                  onSelect={setIngredient}
                />
                <Button
                  label={t('barcode.addToKitchen')}
                  disabled={!valid || !ingredient || addItems.isPending}
                  onPress={addIt}
                />
              </>
            )}
            {log.isError || addItems.isError ? (
              <Banner tone="caution" icon="⚠️">
                {t('errors.saveFailed')}
              </Banner>
            ) : null}
          </View>
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  cameraWrap: { height: 280, borderRadius: radius.lg, overflow: 'hidden' },
});
