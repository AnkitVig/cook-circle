import '@/i18n';

import { DarkTheme, DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { useColorScheme } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { useTheme } from '@/ui/theme';

export default function RootLayout() {
  const scheme = useColorScheme();
  const theme = useTheme();
  const { t } = useTranslation();
  const base = scheme === 'dark' ? DarkTheme : DefaultTheme;
  const navTheme = {
    ...base,
    colors: {
      ...base.colors,
      background: theme.bg,
      card: theme.bg,
      primary: theme.primary,
      text: theme.text,
      border: theme.border,
    },
  };

  return (
    <SafeAreaProvider>
      <ThemeProvider value={navTheme}>
        <Stack screenOptions={{ headerTintColor: theme.primary, headerShadowVisible: false }}>
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="onboarding" options={{ headerShown: false }} />
          <Stack.Screen
            name="recipe/[id]"
            options={{ title: '', headerBackTitle: t('common.back') }}
          />
          <Stack.Screen
            name="cook/[id]"
            options={{ presentation: 'modal', title: t('cook.title') }}
          />
          <Stack.Screen
            name="pantry/add"
            options={{ presentation: 'modal', title: t('kitchen.addTitle') }}
          />
          <Stack.Screen
            name="pantry/[id]"
            options={{
              presentation: 'formSheet',
              title: t('kitchen.itemTitle'),
              sheetAllowedDetents: [0.6, 1],
              sheetGrabberVisible: true,
            }}
          />
        </Stack>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
