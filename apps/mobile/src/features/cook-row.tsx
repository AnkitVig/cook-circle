import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { parseAmount } from '@/ui/format';
import { Card, Txt } from '@/ui/primitives';
import { radius, space, useTheme } from '@/ui/theme';

/**
 * One "what did you use?" line: editable amount plus a "Didn't use" toggle (button
 * alternative to clearing the field). Shared by guest and account cook flows.
 */
export function AmountRow({
  name,
  emoji,
  unit,
  value,
  defaultAmount,
  onChange,
  effect,
  effectTone = 'muted',
  editable = true,
}: {
  name: string;
  emoji: string;
  unit: string;
  value: string;
  defaultAmount: string;
  onChange: (v: string) => void;
  effect: string;
  effectTone?: 'muted' | 'caution';
  editable?: boolean;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const skipped = editable && parseAmount(value) === 0;
  const invalid = editable && parseAmount(value) === null;

  return (
    <Card style={[styles.row, skipped && { opacity: 0.6 }]}>
      <Text style={{ fontSize: 24 }} accessible={false}>
        {emoji}
      </Text>
      <View style={{ flex: 1, gap: 2 }}>
        <Txt variant="label">{name}</Txt>
        <Txt variant="caption" tone={invalid ? 'caution' : effectTone}>
          {invalid ? t('kitchen.invalidAmount') : effect}
        </Txt>
      </View>
      {editable ? (
        <>
          <View style={styles.inputWrap}>
            <TextInput
              value={value}
              onChangeText={onChange}
              keyboardType="decimal-pad"
              selectTextOnFocus
              accessibilityLabel={`${name}, ${t('kitchen.amountLabel')} ${unit}`}
              style={[
                styles.input,
                {
                  borderColor: invalid ? theme.caution : theme.border,
                  color: theme.text,
                  backgroundColor: theme.bg,
                },
              ]}
            />
            <Txt variant="caption" tone="muted">
              {unit}
            </Txt>
          </View>
          <Pressable
            accessibilityRole="checkbox"
            accessibilityState={{ checked: skipped }}
            accessibilityLabel={`${t('cook.didntUse')}: ${name}`}
            onPress={() => onChange(skipped ? defaultAmount : '0')}
            hitSlop={8}
            style={[
              styles.skip,
              {
                borderColor: skipped ? theme.primary : theme.border,
                backgroundColor: skipped ? theme.primarySoft : 'transparent',
              },
            ]}>
            <Text
              style={{
                color: skipped ? theme.primary : theme.textMuted,
                fontSize: 11,
                fontWeight: '700',
                textAlign: 'center',
              }}>
              {t('cook.didntUse')}
            </Text>
          </Pressable>
        </>
      ) : null}
    </Card>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md },
  inputWrap: { alignItems: 'center', gap: 2 },
  input: {
    width: 72,
    minHeight: 44,
    borderWidth: 1,
    borderRadius: radius.sm,
    textAlign: 'center',
    fontSize: 16,
  },
  skip: {
    width: 56,
    minHeight: 44,
    borderWidth: 1,
    borderRadius: radius.sm,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 4,
  },
});
