import type { Metadata, Viewport } from 'next';
import { headers } from 'next/headers';

import { siteUrl } from '@/lib/env';

import './globals.css';

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl()),
  title: { default: 'CookCircle', template: '%s · CookCircle' },
  description:
    'CookCircle helps households cook with what they have and keep private, honest nutrition logs.',
  applicationName: 'CookCircle',
  formatDetection: { email: false, telephone: false, address: false },
};

export const viewport: Viewport = {
  themeColor: [
    { media: '(prefers-color-scheme: light)', color: '#FFF8F0' },
    { media: '(prefers-color-scheme: dark)', color: '#16110D' },
  ],
};

export default async function RootLayout({ children }: LayoutProps<'/'>) {
  // Reading request headers opts every route into per-request rendering, which the CSP
  // nonce requires (Next applies the nonce from the request's CSP header automatically).
  await headers();
  return (
    <html lang="en-CA">
      <body>
        <a className="skip-link" href="#main">
          Skip to content
        </a>
        {children}
      </body>
    </html>
  );
}
