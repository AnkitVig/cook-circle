import type { ConsentState } from 'api-client';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { ToggleRow } from '@/ui/kit';
import { space } from '@/ui/theme';

export type ConsentChoices = Required<
  Pick<ConsentState, 'personalization' | 'product_analytics' | 'model_training'>
>;

/** Every optional purpose starts OFF (gap 1, §14); explanations are plain language. */
export const CONSENTS_OFF: ConsentChoices = {
  personalization: false,
  product_analytics: false,
  model_training: false,
};

const PURPOSES: (keyof ConsentChoices)[] = [
  'personalization',
  'product_analytics',
  'model_training',
];

export function ConsentForm({
  value,
  onChange,
  disabled,
}: {
  value: ConsentChoices;
  onChange: (next: ConsentChoices) => void;
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  return (
    <View style={{ gap: space.sm }}>
      {PURPOSES.map((p) => (
        <ToggleRow
          key={p}
          title={t(`consent.${p}`)}
          description={t(`consent.${p}_desc`)}
          value={value[p]}
          disabled={disabled}
          onChange={(v) => onChange({ ...value, [p]: v })}
        />
      ))}
    </View>
  );
}
