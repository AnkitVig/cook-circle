import '@/i18n';

import { DarkTheme, DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { useColorScheme } from 'react-native';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { AppProviders } from '@/data/providers';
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
  const back = { headerBackTitle: t('common.back') };

  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SafeAreaProvider>
        <AppProviders>
          <ThemeProvider value={navTheme}>
            <Stack screenOptions={{ headerTintColor: theme.primary, headerShadowVisible: false }}>
              <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
              <Stack.Screen name="welcome" options={{ headerShown: false }} />
              <Stack.Screen name="auth" options={{ headerShown: false }} />
              <Stack.Screen name="onboarding" options={{ headerShown: false }} />
              <Stack.Screen name="recipe/[id]" options={{ title: '', ...back }} />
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
                  sheetAllowedDetents: [0.7, 1],
                  sheetGrabberVisible: true,
                }}
              />
              <Stack.Screen
                name="diary/add"
                options={{ presentation: 'modal', title: t('diary.addTitle') }}
              />
              <Stack.Screen
                name="diary/[id]"
                options={{ presentation: 'modal', title: t('diary.editTitle') }}
              />
              <Stack.Screen
                name="household/index"
                options={{ title: t('household.title'), ...back }}
              />
              <Stack.Screen
                name="household/join"
                options={{ title: t('household.joinTitle'), ...back }}
              />
              <Stack.Screen name="invite/[token]" options={{ title: t('household.inviteTitle') }} />
              <Stack.Screen name="saved" options={{ title: t('saved.title'), ...back }} />
              <Stack.Screen
                name="settings/profile"
                options={{ title: t('settings.profile'), ...back }}
              />
              <Stack.Screen
                name="settings/notifications"
                options={{ title: t('settings.notifications'), ...back }}
              />
              <Stack.Screen
                name="settings/privacy"
                options={{ title: t('settings.privacy'), ...back }}
              />
            </Stack>
          </ThemeProvider>
        </AppProviders>
      </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}
