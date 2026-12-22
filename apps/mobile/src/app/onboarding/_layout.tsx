import { Stack } from 'expo-router';

import { useReduceMotion } from '@/ui/kit';

export default function OnboardingLayout() {
  const reduceMotion = useReduceMotion();
  return (
    <Stack
      screenOptions={{ headerShown: false, animation: reduceMotion ? 'none' : 'slide_from_right' }}
    />
  );
}
