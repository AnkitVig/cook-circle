import '@/i18n';

import { DarkTheme, DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { useColorScheme } from 'react-native';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { AppProviders } from '@/data/providers';
import { useReduceMotion } from '@/ui/kit';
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
  const reduceMotion = useReduceMotion();

  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SafeAreaProvider>
        <AppProviders>
          <ThemeProvider value={navTheme}>
            <Stack
              screenOptions={{
                headerTintColor: theme.primary,
                headerShadowVisible: false,
                animation: reduceMotion ? 'none' : 'default',
              }}>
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
                name="plan/add"
                options={{ presentation: 'modal', title: t('plan.addTitle') }}
              />
              <Stack.Screen name="plan/[id]" options={{ title: t('plan.itemTitle'), ...back }} />
              <Stack.Screen
                name="shopping/index"
                options={{ title: t('shopping.title'), ...back }}
              />
              <Stack.Screen
                name="shopping/[id]"
                options={{ title: t('shopping.listTitle'), ...back }}
              />
              <Stack.Screen name="leftovers" options={{ title: t('leftovers.title'), ...back }} />
              <Stack.Screen
                name="receipts/index"
                options={{ title: t('receipts.title'), ...back }}
              />
              <Stack.Screen
                name="receipts/[id]"
                options={{ title: t('receipts.reviewTitle'), ...back }}
              />
              <Stack.Screen
                name="barcode"
                options={{ presentation: 'modal', title: t('barcode.title') }}
              />
              <Stack.Screen name="plan/week" options={{ title: t('plan.title'), ...back }} />
              <Stack.Screen
                name="community/search"
                options={{ title: t('community.search'), ...back }}
              />
              <Stack.Screen
                name="community/post/[id]"
                options={{ title: t('community.postTitle'), ...back }}
              />
              <Stack.Screen name="community/profile/[handle]" options={{ title: '', ...back }} />
              <Stack.Screen
                name="community/setup"
                options={{ title: t('community.setupTitle'), ...back }}
              />
              <Stack.Screen
                name="community/requests"
                options={{ title: t('community.requests'), ...back }}
              />
              <Stack.Screen
                name="community/blocks"
                options={{ title: t('community.blockedMuted'), ...back }}
              />
              <Stack.Screen
                name="community/compose"
                options={{ presentation: 'modal', title: t('community.shareCook') }}
              />
              <Stack.Screen
                name="community/notifications"
                options={{ title: t('community.inbox'), ...back }}
              />
              <Stack.Screen
                name="community/moderation"
                options={{ title: t('moderation.title'), ...back }}
              />
              <Stack.Screen name="chat/index" options={{ title: t('chat.title'), ...back }} />
              <Stack.Screen name="chat/[id]" options={{ title: '', ...back }} />
              <Stack.Screen
                name="chat/details/[id]"
                options={{ title: t('chat.detailsTitle'), ...back }}
              />
              <Stack.Screen
                name="chat/new"
                options={{ presentation: 'modal', title: t('chat.newTitle') }}
              />
              <Stack.Screen name="ugc/index" options={{ title: t('ugc.myRecipes'), ...back }} />
              <Stack.Screen
                name="ugc/edit"
                options={{ presentation: 'modal', title: t('ugc.editTitle') }}
              />
              <Stack.Screen name="ugc/[id]" options={{ title: '', ...back }} />
              <Stack.Screen
                name="settings/reminders"
                options={{ title: t('reminders.title'), ...back }}
              />
              <Stack.Screen name="share/index" options={{ title: t('share.title'), ...back }} />
              <Stack.Screen
                name="share/cooking"
                options={{ title: t('share.cookingTitle'), ...back }}
              />
              <Stack.Screen name="circles/index" options={{ title: t('circles.title'), ...back }} />
              <Stack.Screen
                name="circles/new"
                options={{ presentation: 'modal', title: t('circles.new') }}
              />
              <Stack.Screen name="circles/[id]/index" options={{ title: '', ...back }} />
              <Stack.Screen
                name="circles/[id]/invite"
                options={{ title: t('circles.invite'), ...back }}
              />
              <Stack.Screen name="join/[token]" options={{ title: t('join.title') }} />
              <Stack.Screen
                name="gatherings/index"
                options={{ title: t('gatherings.title'), ...back }}
              />
              <Stack.Screen
                name="gatherings/new"
                options={{ title: t('gatherings.new'), ...back }}
              />
              <Stack.Screen name="gatherings/[id]/index" options={{ title: '', ...back }} />
              <Stack.Screen
                name="gatherings/[id]/guests"
                options={{ title: t('gatherings.guests'), ...back }}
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
