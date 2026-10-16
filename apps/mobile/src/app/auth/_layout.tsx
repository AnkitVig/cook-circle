import { Stack } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { useReduceMotion } from '@/ui/kit';
import { useTheme } from '@/ui/theme';

export default function AuthLayout() {
  const { t } = useTranslation();
  const theme = useTheme();
  const reduceMotion = useReduceMotion();
  return (
    <Stack
      screenOptions={{
        animation: reduceMotion ? 'none' : 'default',
        headerShadowVisible: false,
        headerTintColor: theme.primary,
        headerBackTitle: t('common.back'),
        title: '',
        headerStyle: { backgroundColor: theme.bg },
      }}>
      <Stack.Screen name="age" options={{ headerShown: false, gestureEnabled: false }} />
      <Stack.Screen name="blocked" options={{ headerShown: false, gestureEnabled: false }} />
      <Stack.Screen name="consent" options={{ headerShown: false, gestureEnabled: false }} />
      <Stack.Screen name="import" options={{ headerShown: false, gestureEnabled: false }} />
    </Stack>
  );
}
