import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { CATEGORY_ORDER } from '@/domain/catalog';
import { useSwitch } from '@/data/cycle2';
import { useKitchenItems } from '@/features/adapters';
import type { KitchenItem } from '@/features/kitchen-model';
import { formatQty } from '@/ui/format';
import { Banner, ErrorState, LinkRow, SkeletonList } from '@/ui/kit';
import { Button, EmptyState, Pill, Screen, Txt } from '@/ui/primitives';
import { radius, space, useTheme } from '@/ui/theme';

const norm = (s: string) => s.toLowerCase().trim();

/**
 * Household kitchen (FR-03, E04-T03). In account mode it refreshes on focus/foreground and
 * picks up other members' changes within ~15 s while visible (E04-T05).
 */
export default function KitchenScreen() {
  const { t } = useTranslation();
  const theme = useTheme();
  const kitchen = useKitchenItems({ watch: true });
  const barcode = useSwitch('barcode.lookup.enabled');
  const receipts = useSwitch('receipts.import.enabled');
  const planning = useSwitch('planning.enabled');
  const [query, setQuery] = useState('');
  const present = kitchen.items.filter((i) => !i.empty);

  const sections = useMemo(() => {
    const q = norm(query);
    const items = kitchen.items.filter((i) => !q || norm(i.name).includes(q));
    const order = [
      ...CATEGORY_ORDER,
      ...new Set(items.map((i) => i.category).filter((c) => !CATEGORY_ORDER.includes(c as never))),
    ];
    return order
      .map((category) => ({
        category,
        items: items
          .filter((i) => i.category === category)
          .sort(
            (a, b) =>
              Number(b.useSoon) - Number(a.useSoon) ||
              Number(a.empty) - Number(b.empty) ||
              a.name.localeCompare(b.name),
          ),
      }))
      .filter((s) => s.items.length > 0);
  }, [kitchen.items, query]);

  const soon = present.filter((i) => i.useSoon).length;

  return (
    <Screen
      refreshing={kitchen.refreshing}
      onRefresh={kitchen.account ? () => void kitchen.refetch() : undefined}>
      <Txt variant="display" accessibilityRole="header">
        {t('kitchen.title')}
      </Txt>
      <Txt tone="muted">{t('kitchen.subtitle', { count: present.length })}</Txt>
      {planning ? (
        <View style={{ marginTop: space.md }}>
          <LinkRow
            emoji="🗓️"
            title={t('plan.thisWeek')}
            value={t('plan.thisWeekValue')}
            onPress={() => router.push('/plan/week')}
          />
        </View>
      ) : null}
      <Button
        icon="➕"
        label={t('kitchen.add')}
        onPress={() => router.push('/pantry/add')}
        style={{ marginTop: space.lg, marginBottom: barcode || receipts ? space.sm : space.lg }}
      />
      {barcode || receipts ? (
        <View
          style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm, marginBottom: space.lg }}>
          {barcode ? (
            <Button
              variant="secondary"
              icon="🏷️"
              label={t('barcode.scanShort')}
              onPress={() => router.push('/barcode')}
              style={{ flex: 1 }}
            />
          ) : null}
          {receipts ? (
            <Button
              variant="secondary"
              icon="🧾"
              label={t('receipts.importShort')}
              onPress={() => router.push('/receipts')}
              style={{ flex: 1 }}
            />
          ) : null}
        </View>
      ) : null}

      {kitchen.stale ? (
        <View style={{ marginBottom: space.md }}>
          <Banner tone="caution" icon="📶">
            {t('kitchen.offline')}
          </Banner>
        </View>
      ) : null}
      {soon > 0 ? (
        <View style={{ marginBottom: space.md }}>
          <Banner tone="caution" icon="⏳">
            {t('kitchen.useSoonSummary', { count: soon })}
          </Banner>
        </View>
      ) : null}

      {kitchen.loading ? (
        <SkeletonList count={3} height={100} />
      ) : kitchen.error && !kitchen.stale ? (
        <ErrorState onRetry={() => void kitchen.refetch()} />
      ) : kitchen.items.length === 0 ? (
        <EmptyState emoji="🧺" title={t('kitchen.emptyTitle')} body={t('kitchen.emptyBody')} />
      ) : (
        <>
          <TextInput
            value={query}
            onChangeText={setQuery}
            placeholder={t('kitchen.filterPlaceholder')}
            placeholderTextColor={theme.textMuted}
            accessibilityLabel={t('kitchen.filterPlaceholder')}
            autoCorrect={false}
            autoCapitalize="none"
            clearButtonMode="while-editing"
            style={[
              styles.search,
              { backgroundColor: theme.surface, borderColor: theme.border, color: theme.text },
            ]}
          />
          {sections.map((s) => (
            <View key={s.category} style={{ marginTop: space.xl }}>
              <Txt
                variant="label"
                tone="muted"
                accessibilityRole="header"
                style={{ marginBottom: space.sm }}>
                {t(`category.${s.category}`, { defaultValue: s.category }).toUpperCase()}
              </Txt>
              <View
                style={[
                  styles.group,
                  { backgroundColor: theme.surface, borderColor: theme.border },
                ]}>
                {s.items.map((item, i) => (
                  <PantryRow key={item.id} item={item} last={i === s.items.length - 1} />
                ))}
              </View>
            </View>
          ))}
        </>
      )}
    </Screen>
  );
}

function PantryRow({ item, last }: { item: KitchenItem; last: boolean }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const amount =
    item.quantity === null
      ? t('kitchen.amountUnknown')
      : item.empty
        ? t('kitchen.usedUp')
        : formatQty(item.quantity, item.unit as never);
  const label = [item.name, amount, item.useSoon ? t('kitchen.useSoon') : null]
    .filter(Boolean)
    .join(', ');

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityHint={t('kitchen.itemTitle')}
      onPress={() => router.push({ pathname: '/pantry/[id]', params: { id: item.id } })}
      style={({ pressed }) => [
        styles.row,
        !last && { borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: theme.border },
        pressed && { backgroundColor: theme.surfaceAlt },
        item.useSoon && { borderLeftWidth: 4, borderLeftColor: theme.caution },
      ]}>
      <Text style={styles.rowEmoji} accessible={false}>
        {item.emoji}
      </Text>
      <View style={{ flex: 1, gap: 2 }}>
        <Txt variant="label">{item.name}</Txt>
        {item.useSoon ? (
          <Txt variant="caption" tone="caution">
            {t('kitchen.useSoon')}
          </Txt>
        ) : null}
      </View>
      {item.quantity === null ? (
        <Pill tone="caution" label={amount} />
      ) : item.empty ? (
        <Pill tone="neutral" label={amount} />
      ) : (
        <Txt tone="muted">{amount}</Txt>
      )}
      <Text style={{ color: theme.textMuted, fontSize: 20 }} accessible={false}>
        ›
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  search: {
    minHeight: 48,
    borderRadius: radius.md,
    borderWidth: 1,
    paddingHorizontal: space.lg,
    fontSize: 16,
  },
  group: { borderRadius: radius.lg, borderWidth: 1, overflow: 'hidden' },
  row: {
    minHeight: 56,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingVertical: space.sm,
  },
  rowEmoji: { fontSize: 24, width: 32, textAlign: 'center' },
});
