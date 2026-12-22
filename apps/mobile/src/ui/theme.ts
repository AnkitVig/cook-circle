import { useColorScheme } from 'react-native';

import type { Cuisine } from '@/domain/types';

const light = {
  bg: '#FFF8F0',
  surface: '#FFFFFF',
  surfaceAlt: '#FBEEDF',
  text: '#2A1C12',
  textMuted: '#76604F',
  border: '#EBDCCB',
  primary: '#A84416',
  primaryPressed: '#8B3712',
  onPrimary: '#FFFFFF',
  primarySoft: '#FDE5D1',
  success: '#2E8B57',
  successSoft: '#DDF1E5',
  caution: '#9A6A0B',
  cautionSoft: '#FBEFC9',
  neutralSoft: '#EFE7DF',
  danger: '#B4361A',
};

type Palette = typeof light;

const dark: Palette = {
  bg: '#16110D',
  surface: '#211A15',
  surfaceAlt: '#2C231C',
  text: '#F8EEE4',
  textMuted: '#BCA897',
  border: '#3A2F27',
  primary: '#F0883A',
  primaryPressed: '#D9732A',
  onPrimary: '#1B120B',
  primarySoft: '#3D2A1B',
  success: '#5FC38D',
  successSoft: '#1E3428',
  caution: '#E6B651',
  cautionSoft: '#3A2F17',
  neutralSoft: '#2E2620',
  danger: '#F2805C',
};

export type Theme = Palette;

export function useTheme(): Theme {
  return useColorScheme() === 'dark' ? dark : light;
}

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 } as const;
export const radius = { sm: 10, md: 14, lg: 20, pill: 999 } as const;
/** Minimum touch target from the platform accessibility guidelines. */
export const TOUCH = 48;

export const CUISINE_FLAG: Record<Cuisine, string> = {
  indian: '🇮🇳',
  american: '🇺🇸',
  canadian: '🇨🇦',
};
