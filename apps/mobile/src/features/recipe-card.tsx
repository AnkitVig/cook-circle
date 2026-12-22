import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import ReanimatedSwipeable, {
  type SwipeableMethods,
} from 'react-native-gesture-handler/ReanimatedSwipeable';

import { useReduceMotion } from '@/ui/kit';
import { Button, Card, Pill, Txt } from '@/ui/primitives';
import { CUISINE_FLAG, radius, space, useTheme } from '@/ui/theme';

/** What a recommendation card shows, whichever mode produced it. */
export type CardModel = {
  key: string;
  recipeId: string;
  title: string;
  emoji: string;
  cuisine: string;
  minutes: number;
  servings: number;
  atHome: number;
  total: number;
  /** Every amount known to be enough; presence alone is not enough stock. */
  confirmed: boolean;
  missing: string;
  checkAmount: string;
  reason: string | null;
  nutrition: string[];
  draft: boolean;
  notes: string[];
  saved?: boolean;
};

type Actions = {
  onCook: () => void;
  onSkip: () => void;
  onSave?: () => void;
  onHide?: () => void;
  onPlan?: () => void;
};

function Coverage({ card }: { card: CardModel }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const ratio = card.total > 0 ? card.atHome / card.total : 0;
  const text = card.confirmed
    ? t('today.coverageConfirmed', { total: card.total })
    : t('today.coverageAtHome', { have: card.atHome, total: card.total });
  return (
    <View accessible accessibilityLabel={text} style={{ gap: 6 }}>
      <View style={[styles.track, { backgroundColor: theme.neutralSoft }]}>
        <View
          style={[
            styles.fill,
            {
              width: `${Math.round(ratio * 100)}%`,
              backgroundColor: card.confirmed ? theme.success : theme.primary,
            },
          ]}
        />
      </View>
      <Txt variant="caption" tone={card.confirmed ? 'success' : 'muted'}>
        {text}
      </Txt>
    </View>
  );
}

function Meta({ card }: { card: CardModel }) {
  const { t } = useTranslation();
  const flag = CUISINE_FLAG[card.cuisine as keyof typeof CUISINE_FLAG] ?? '';
  return (
    <Txt variant="caption" tone="muted">
      {`${flag} ${t(`cuisine.${card.cuisine}`, { defaultValue: card.cuisine })} · ${t('common.minutes', { count: card.minutes })} · ${t('common.servings', { count: card.servings })}`}
    </Txt>
  );
}

/** Large "Today" card. Swipe right saves, swipe left skips; buttons always do the same. */
export function RecipeCard({ card, ...actions }: { card: CardModel } & Actions) {
  const theme = useTheme();
  const { t } = useTranslation();
  const reduceMotion = useReduceMotion();
  const ref = useRef<SwipeableMethods>(null);

  const body = (
    <Card style={{ gap: space.md }}>
      <View style={styles.head}>
        <View style={[styles.emojiBox, { backgroundColor: theme.surfaceAlt }]}>
          <Text style={{ fontSize: 34 }} accessible={false}>
            {card.emoji}
          </Text>
        </View>
        <View style={{ flex: 1, gap: 2 }}>
          <Txt variant="heading">{card.title}</Txt>
          <Meta card={card} />
        </View>
      </View>

      <Coverage card={card} />

      <View style={{ gap: 6 }}>
        {card.reason ? <Txt variant="caption">{`✨ ${card.reason}`}</Txt> : null}
        {card.nutrition.length > 0 ? (
          <Txt variant="caption" tone="muted">
            {`${t('recipe.estimate')} ${card.nutrition.join(' · ')} ${t('today.perServing')}`}
          </Txt>
        ) : null}
        <View style={styles.pills}>
          {card.draft ? <Pill tone="neutral" label={t('recipe.draftLabel')} /> : null}
          {card.missing ? (
            <Pill tone="neutral" label={t('today.need', { list: card.missing })} />
          ) : null}
          {card.checkAmount ? (
            <Pill tone="caution" label={t('today.checkAmount', { list: card.checkAmount })} />
          ) : null}
          {card.notes.includes('halal_meat') ? (
            <Pill tone="primary" label={t('today.halalNote')} />
          ) : null}
          {card.notes.includes('check_labels') ? (
            <Pill tone="caution" label={t('today.labelsNote')} />
          ) : null}
        </View>
      </View>

      <View style={styles.actions}>
        <Button
          style={{ flex: 1, minWidth: 140 }}
          label={t('today.cookThis')}
          accessibilityHint={t('today.cookThisHint', { title: card.title })}
          onPress={actions.onCook}
        />
        {actions.onSave ? (
          <Button
            variant="secondary"
            icon={card.saved ? '★' : '☆'}
            label={card.saved ? t('today.saved') : t('today.save')}
            accessibilityHint={card.title}
            onPress={actions.onSave}
          />
        ) : null}
      </View>
      <View style={styles.actions}>
        <Button
          variant="ghost"
          label={t('today.skip')}
          accessibilityHint={card.title}
          onPress={actions.onSkip}
          style={{ flex: 1 }}
        />
        {actions.onHide ? (
          <Button
            variant="ghost"
            label={t('today.hide')}
            accessibilityHint={card.title}
            onPress={actions.onHide}
            style={{ flex: 1 }}
          />
        ) : null}
        {actions.onPlan ? (
          <Button
            variant="ghost"
            label={t('plan.planThis')}
            accessibilityHint={card.title}
            onPress={actions.onPlan}
            style={{ flex: 1 }}
          />
        ) : null}
      </View>
    </Card>
  );

  const swipeAction = (label: string, bg: string, fg: string, align: 'flex-start' | 'flex-end') => (
    <View
      style={[styles.swipeAction, { backgroundColor: bg, alignItems: align }]}
      importantForAccessibility="no-hide-descendants"
      accessibilityElementsHidden>
      <Text style={{ color: fg, fontWeight: '800', fontSize: 16 }}>{label}</Text>
    </View>
  );

  return (
    <ReanimatedSwipeable
      ref={ref}
      // Reduce motion: no sliding card; the same actions stay available as buttons.
      enabled={!reduceMotion}
      friction={2}
      leftThreshold={90}
      rightThreshold={90}
      renderLeftActions={
        actions.onSave
          ? () =>
              swipeAction(
                card.saved ? t('today.unsave') : t('today.save'),
                theme.successSoft,
                theme.success,
                'flex-start',
              )
          : undefined
      }
      renderRightActions={() =>
        swipeAction(t('today.skip'), theme.neutralSoft, theme.textMuted, 'flex-end')
      }
      onSwipeableOpen={(direction) => {
        ref.current?.close();
        // 'right' = the content moved right (left panel shown): save. 'left' = skip.
        if (direction === 'right') actions.onSave?.();
        else actions.onSkip();
      }}>
      {body}
    </ReanimatedSwipeable>
  );
}

/** Compact card for horizontal rows. */
export function MiniCard({ card, onPress }: { card: CardModel; onPress: () => void }) {
  const theme = useTheme();
  const { t } = useTranslation();
  const coverage = t('today.coverageAtHome', { have: card.atHome, total: card.total });
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${card.title}. ${coverage}${card.reason ? `. ${card.reason}` : ''}`}
      onPress={onPress}
      style={({ pressed }) => [
        styles.mini,
        {
          backgroundColor: pressed ? theme.surfaceAlt : theme.surface,
          borderColor: theme.border,
        },
      ]}>
      <View style={[styles.miniEmoji, { backgroundColor: theme.surfaceAlt }]}>
        <Text style={{ fontSize: 30 }} accessible={false}>
          {card.emoji}
        </Text>
      </View>
      <Txt variant="label" numberOfLines={2}>
        {card.title}
      </Txt>
      <Txt variant="caption" tone="muted">
        {t('common.minutes', { count: card.minutes })}
      </Txt>
      <Txt variant="caption" tone={card.confirmed ? 'success' : 'muted'} numberOfLines={1}>
        {coverage}
      </Txt>
      {card.draft ? <Pill tone="neutral" label={t('recipe.draftLabel')} /> : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  emojiBox: {
    width: 64,
    height: 64,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  track: { height: 8, borderRadius: 4, overflow: 'hidden' },
  fill: { height: 8, borderRadius: 4 },
  pills: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  swipeAction: {
    flex: 1,
    justifyContent: 'center',
    paddingHorizontal: space.xl,
    borderRadius: radius.lg,
  },
  mini: {
    width: 180,
    borderRadius: radius.lg,
    borderWidth: 1,
    padding: space.md,
    gap: 4,
  },
  miniEmoji: {
    height: 72,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: space.xs,
  },
});
