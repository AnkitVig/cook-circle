import { getLocales } from 'expo-localization';
import { createInstance } from 'i18next';
import { initReactI18next } from 'react-i18next';

import enCA from './en-CA.json';
import frCA from './fr-CA.json';

export const SUPPORTED_LOCALES = ['en-CA', 'fr-CA'] as const;

function deviceLocale(): string {
  const tag = getLocales()[0]?.languageTag ?? 'en-CA';
  if (tag.startsWith('fr')) return 'fr-CA';
  return 'en-CA';
}

const i18n = createInstance();

// fr-CA falls back to English for any key not yet translated.
void i18n.use(initReactI18next).init({
  resources: { 'en-CA': { translation: enCA }, 'fr-CA': { translation: frCA } },
  lng: deviceLocale(),
  fallbackLng: 'en-CA',
  interpolation: { escapeValue: false },
  returnNull: false,
});

export default i18n;
