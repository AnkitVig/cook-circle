import type { ConfigContext, ExpoConfig } from 'expo/config';

/**
 * Dynamic config layered on app.json. Values come from the environment (EAS secrets / .env),
 * never from source (D-091). Optional integrations are omitted when not configured.
 */
const WEB_DOMAIN = process.env.EXPO_PUBLIC_WEB_DOMAIN ?? 'cookcircle.app'; // placeholder, O-007
const GOOGLE_IOS_URL_SCHEME = process.env.GOOGLE_IOS_URL_SCHEME; // reversed iOS client id

// Permission purpose strings (D-185). Each is asked only when the person starts that action,
// and must stay accurate: the camera is used only for receipts and barcodes, the photo library
// only to pick a receipt photo, and nothing records audio.
const CAMERA_PURPOSE =
  'CookCircle uses the camera only when you choose to photograph a receipt or scan a food barcode.';
const PHOTOS_PURPOSE =
  'CookCircle opens your photos only when you choose a receipt picture to import. Receipts stay private to you.';

export default ({ config }: ConfigContext): ExpoConfig => {
  const plugins: ExpoConfig['plugins'] = [
    ...(config.plugins ?? []),
    'expo-apple-authentication',
    'expo-sharing',
    ['expo-notifications', {}],
    [
      'expo-camera',
      {
        cameraPermission: CAMERA_PURPOSE,
        microphonePermission: false,
        recordAudioAndroid: false,
        barcodeScannerEnabled: true,
      },
    ],
    [
      'expo-image-picker',
      {
        photosPermission: PHOTOS_PURPOSE,
        cameraPermission: CAMERA_PURPOSE,
        microphonePermission: false,
      },
    ],
  ];
  if (GOOGLE_IOS_URL_SCHEME) {
    plugins.push([
      '@react-native-google-signin/google-signin',
      { iosUrlScheme: GOOGLE_IOS_URL_SCHEME },
    ]);
  }

  return {
    ...config,
    name: config.name ?? 'CookCircle',
    slug: config.slug ?? 'cookcircle',
    plugins,
    ios: {
      ...config.ios,
      // Sign in with Apple is required whenever another social login is offered (guideline 4.8).
      usesAppleSignIn: true,
      associatedDomains: [`applinks:${WEB_DOMAIN}`],
      infoPlist: {
        ...config.ios?.infoPlist,
        // Only standard HTTPS/TLS: exempt from export-compliance paperwork.
        ITSAppUsesNonExemptEncryption: false,
        NSCameraUsageDescription: CAMERA_PURPOSE,
        NSPhotoLibraryUsageDescription: PHOTOS_PURPOSE,
      },
      privacyManifests: {
        // No tracking, no tracking domains: no App Tracking Transparency prompt (constitution XI).
        NSPrivacyTracking: false,
        NSPrivacyTrackingDomains: [],
        NSPrivacyCollectedDataTypes: [
          {
            NSPrivacyCollectedDataType: 'NSPrivacyCollectedDataTypeEmailAddress',
            NSPrivacyCollectedDataTypeLinked: true,
            NSPrivacyCollectedDataTypeTracking: false,
            NSPrivacyCollectedDataTypePurposes: [
              'NSPrivacyCollectedDataTypePurposeAppFunctionality',
            ],
          },
          {
            // Food diary and nutrition targets are health data, used only to run the app.
            NSPrivacyCollectedDataType: 'NSPrivacyCollectedDataTypeHealth',
            NSPrivacyCollectedDataTypeLinked: true,
            NSPrivacyCollectedDataTypeTracking: false,
            NSPrivacyCollectedDataTypePurposes: [
              'NSPrivacyCollectedDataTypePurposeAppFunctionality',
            ],
          },
          {
            NSPrivacyCollectedDataType: 'NSPrivacyCollectedDataTypeOtherUserContent',
            NSPrivacyCollectedDataTypeLinked: true,
            NSPrivacyCollectedDataTypeTracking: false,
            NSPrivacyCollectedDataTypePurposes: [
              'NSPrivacyCollectedDataTypePurposeAppFunctionality',
            ],
          },
          {
            // Only with the user's product-analytics consent, pseudonymous identifiers.
            NSPrivacyCollectedDataType: 'NSPrivacyCollectedDataTypeProductInteraction',
            NSPrivacyCollectedDataTypeLinked: false,
            NSPrivacyCollectedDataTypeTracking: false,
            NSPrivacyCollectedDataTypePurposes: ['NSPrivacyCollectedDataTypePurposeAnalytics'],
          },
          {
            NSPrivacyCollectedDataType: 'NSPrivacyCollectedDataTypeCrashData',
            NSPrivacyCollectedDataTypeLinked: false,
            NSPrivacyCollectedDataTypeTracking: false,
            NSPrivacyCollectedDataTypePurposes: [
              'NSPrivacyCollectedDataTypePurposeAppFunctionality',
            ],
          },
        ],
        NSPrivacyAccessedAPITypes: [
          {
            NSPrivacyAccessedAPIType: 'NSPrivacyAccessedAPICategoryUserDefaults',
            NSPrivacyAccessedAPITypeReasons: ['CA92.1'],
          },
        ],
      },
    },
    android: {
      ...config.android,
      // No location, contacts, microphone or tracking permissions are requested.
      blockedPermissions: [
        'android.permission.ACCESS_FINE_LOCATION',
        'android.permission.ACCESS_COARSE_LOCATION',
        'android.permission.READ_CONTACTS',
        'android.permission.RECORD_AUDIO',
        'com.google.android.gms.permission.AD_ID',
      ],
      intentFilters: [
        {
          action: 'VIEW',
          autoVerify: true,
          data: [
            { scheme: 'https', host: WEB_DOMAIN, pathPrefix: '/invite' },
            { scheme: 'https', host: WEB_DOMAIN, pathPrefix: '/r' },
            { scheme: 'https', host: WEB_DOMAIN, pathPrefix: '/join' },
          ],
          category: ['BROWSABLE', 'DEFAULT'],
        },
      ],
    },
    extra: {
      ...config.extra,
      googleSignInConfigured: Boolean(GOOGLE_IOS_URL_SCHEME),
    },
  };
};
