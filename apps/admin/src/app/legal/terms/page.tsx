import type { Metadata } from 'next';
import Link from 'next/link';

import { DraftBanner } from '@/components/DraftBanner';
import { PublicShell } from '@/components/SiteChrome';
import { contactEmail } from '@/lib/env';

export const metadata: Metadata = {
  title: 'Terms of use (draft)',
  description: 'Draft terms of use for CookCircle. Requires legal review.',
};

export default function TermsPage() {
  const contact = contactEmail();
  return (
    <PublicShell>
      <article className="prose">
        <h1>Terms of use</h1>
        <DraftBanner updated="15 October 2026" />

        <h2 id="agreement">1. Agreement</h2>
        <p>
          By using CookCircle you agree to these terms and to our{' '}
          <Link href="/legal/privacy">privacy policy</Link>. If you don&apos;t agree, please
          don&apos;t use the app. [Legal entity name and address to be added.]
        </p>

        <h2 id="eligibility">2. Who can use CookCircle</h2>
        <p>
          You must meet the minimum age we ask you to confirm when creating an account. [Minimum age
          and parental-consent rules to be confirmed with counsel.]
        </p>

        <h2 id="account">3. Your account and household</h2>
        <ul>
          <li>Keep access to your email or Apple/Google account secure.</li>
          <li>
            Household owners can invite and remove members. Pantry and cooking records are shared
            with everyone in the household; your nutrition log and targets are not.
          </li>
          <li>Only invite people you know, and only to households you manage.</li>
        </ul>

        <h2 id="not-medical">4. Not medical or food-safety advice</h2>
        <p>
          CookCircle provides general information to help you plan and cook. It is not medical,
          dietetic or food-safety advice. Nutrition values may be estimated or missing, and we label
          them when they are. Always check ingredient labels for allergens, and talk to a health
          professional about dietary needs. Allergen and diet filters reduce risk but can&apos;t
          guarantee a recipe or product is safe for you.
        </p>

        <h2 id="acceptable-use">5. Acceptable use</h2>
        <p>Don&apos;t misuse CookCircle. For example, don&apos;t:</p>
        <ul>
          <li>access other people&apos;s data or households without permission;</li>
          <li>interfere with or overload the service, or bypass its security;</li>
          <li>use the service to harass anyone or to share unlawful content.</li>
        </ul>

        <h2 id="content">6. Content</h2>
        <p>
          You keep ownership of what you add, and give us permission to store and process it to run
          the service for you and your household. Recipes and nutrition data we provide are licensed
          to you for personal use. [Licence terms for future community features to be added before
          they launch.]
        </p>

        <h2 id="subscriptions">7. Paid features</h2>
        <p>
          CookCircle is free today. If we add paid features, purchases will go through the App Store
          or Google Play and their terms will apply. [To be completed before billing launches.]
        </p>

        <h2 id="ending">8. Ending your use</h2>
        <p>
          You can stop using CookCircle and <Link href="/account/delete">delete your account</Link>{' '}
          at any time. We may suspend accounts that break these terms, and will tell you why unless
          the law prevents it.
        </p>

        <h2 id="liability">9. Disclaimers and liability</h2>
        <p>
          [Warranty disclaimer, limitation of liability and consumer-law carve-outs to be drafted by
          counsel for each province and country where CookCircle is offered.]
        </p>

        <h2 id="changes">10. Changes</h2>
        <p>We&apos;ll tell you in the app before material changes to these terms take effect.</p>

        <h2 id="law">11. Governing law</h2>
        <p>[Governing law and venue to be confirmed with counsel.]</p>

        <h2 id="contact">12. Contact</h2>
        <p>
          <a href={`mailto:${contact}`}>{contact}</a>
        </p>
      </article>
    </PublicShell>
  );
}
