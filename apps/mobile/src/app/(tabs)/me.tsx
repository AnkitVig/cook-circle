import { router, type Href } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { Alert, Pressable, StyleSheet, Text, View } from 'react-native';

import { RECIPE_BY_ID } from '@/domain/recipes';
import { useAppStore } from '@/store/app-store';
import { Button, Card, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { CUISINE_FLAG, radius, space, useTheme } from '@/ui/theme';

export default function MeScreen() {
  const { t } = useTranslation();
  const prefs = useAppStore((s) => s.prefs);
  const targets = useAppStore((s) => s.targets);
  const cooks = useAppStore((s) => s.cooks);
  const undoCook = useAppStore((s) => s.undoCook);
  const resetAll = useAppStore((s) => s.resetAll);

  const dietLine = [
    t(`diet.${prefs.diet}`),
    ...prefs.exclusions.map((e) => t(`exclusion.${e}`)),
    prefs.allergens.length
      ? t('me.allergies', { list: prefs.allergens.map((a) => t(`allergen.${a}`)).join(', ') })
      : t('me.noAllergies'),
  ].join(' · ');

  const targetLine =
    targets.mode === 'custom'
      ? `${targets.kcal} kcal · P ${targets.proteinG} g · C ${targets.carbsG} g · F ${targets.fatG} g`
      : targets.mode === 'more_protein'
        ? t('onboarding.targetProtein')
        : t('me.targetsNone');

  const confirmReset = () =>
    Alert.alert(t('me.reset'), t('me.resetConfirm'), [
      { text: t('common.cancel'), style: 'cancel' },
      { text: t('me.resetAction'), style: 'destructive', onPress: () => resetAll() },
    ]);

  return (
    <Screen>
      <Txt variant="display" accessibilityRole="header">
        {t('me.title')}
      </Txt>
      <Txt variant="caption" tone="muted" style={{ marginTop: space.xs }}>
        {`🔒 ${t('me.privacyNote')}`}
      </Txt>

      <View style={{ gap: space.sm, marginTop: space.xl }}>
        <SettingRow
          emoji="🌍"
          title={t('me.cuisines')}
          value={`${prefs.cuisines.map((c) => `${CUISINE_FLAG[c]} ${t(`cuisine.${c}`)}`).join('  ')} · ${t('common.people', { count: prefs.householdSize })}`}
          href="/onboarding?edit=1"
        />
        <SettingRow
          emoji="🥗"
          title={t('me.diet')}
          value={`${dietLine} · ${t('me.spice')}: ${t(`spice.${prefs.spice}`)}`}
          href="/onboarding/diet?edit=1"
        />
        <SettingRow
          emoji="🎯"
          title={t('me.targets')}
          value={targetLine}
          href="/onboarding/targets?edit=1"
        />
      </View>

      <SectionTitle>{t('me.history')}</SectionTitle>
      {cooks.length === 0 ? (
        <Txt tone="muted">{t('me.historyEmpty')}</Txt>
      ) : (
        <View style={{ gap: space.sm }}>
          {cooks.slice(0, 20).map((c) => {
            const recipe = RECIPE_BY_ID.get(c.recipeId);
            return (
              <Card key={c.id} style={styles.cook}>
                <Text style={{ fontSize: 26 }}>{recipe?.emoji ?? '🍽️'}</Text>
                <View style={{ flex: 1 }}>
                  <Txt variant="label">{recipe?.name ?? c.recipeId}</Txt>
                  <Txt variant="caption" tone="muted">
                    {`${new Date(c.cookedAt).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })} · ${t('common.servings', { count: c.servingsMade })}`}
                  </Txt>
                </View>
                {c.undoneAt ? (
                  <Txt variant="caption" tone="muted">
                    {t('me.undone')}
                  </Txt>
                ) : (
                  <Button variant="ghost" label={t('common.undo')} onPress={() => undoCook(c.id)} />
                )}
              </Card>
            );
          })}
        </View>
      )}

      <Button
        variant="danger"
        label={t('me.reset')}
        onPress={confirmReset}
        style={{ marginTop: space.xxl }}
      />
    </Screen>
  );
}

function SettingRow({
  emoji,
  title,
  value,
  href,
}: {
  emoji: string;
  title: string;
  value: string;
  href: Href;
}) {
  const theme = useTheme();
  const { t } = useTranslation();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${title}: ${value}`}
      accessibilityHint={t('common.edit')}
      onPress={() => router.push(href)}
      style={({ pressed }) => [
        styles.setting,
        { backgroundColor: pressed ? theme.surfaceAlt : theme.surface, borderColor: theme.border },
      ]}>
      <Text style={{ fontSize: 24 }}>{emoji}</Text>
      <View style={{ flex: 1, gap: 2 }}>
        <Txt variant="label">{title}</Txt>
        <Txt variant="caption" tone="muted">
          {value}
        </Txt>
      </View>
      <Txt variant="label" tone="primary">
        {t('common.edit')}
      </Txt>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  setting: {
    minHeight: 64,
    borderRadius: radius.md,
    borderWidth: 1,
    padding: space.md + 2,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
  },
  cook: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md },
});
