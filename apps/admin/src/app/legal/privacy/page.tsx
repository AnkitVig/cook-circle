import type { Metadata } from 'next';
import Link from 'next/link';

import { DraftBanner } from '@/components/DraftBanner';
import { PublicShell } from '@/components/SiteChrome';
import { contactEmail } from '@/lib/env';

export const metadata: Metadata = {
  title: 'Privacy policy (draft)',
  description: 'Draft privacy policy for CookCircle. Requires legal review.',
};

export default function PrivacyPage() {
  const contact = contactEmail();
  return (
    <PublicShell>
      <article className="prose">
        <h1>Privacy policy</h1>
        <DraftBanner updated="15 October 2026" />

        <p>
          CookCircle (&ldquo;we&rdquo;) makes an app for sharing a household pantry, finding dishes
          to cook and keeping a private nutrition log. This policy explains what we collect, why,
          who can see it, and the choices you have. We wrote it to match what the app actually does;
          where something is not built yet, we say so.
        </p>

        <h2 id="summary">The short version</h2>
        <ul>
          <li>No ads, no selling data, no cross-app tracking.</li>
          <li>
            Your nutrition targets and food log are private to you. Other household members
            can&apos;t see them, and cooking a meal never records that you ate it.
          </li>
          <li>
            Analytics, personalised suggestions, model training and marketing email each need your
            separate consent, and all are off until you turn them on.
          </li>
          <li>You can export your data or delete your account at any time.</li>
        </ul>

        <h2 id="collect">What we collect</h2>
        <h3>Account</h3>
        <ul>
          <li>
            Your email address, or the identifier Apple or Google gives us if you sign in with them.
            We don&apos;t use passwords.
          </li>
          <li>Display name, language and region settings, and an age confirmation.</li>
        </ul>
        <p>
          You can use the app without an account (&ldquo;guest mode&rdquo;); guest data stays on
          your device and is not sent to us.
        </p>

        <h3>Household and pantry (shared with your household)</h3>
        <ul>
          <li>Household name, members and their roles, and invitations you send.</li>
          <li>
            Pantry items, quantities you enter, use-soon dates, and records of what was cooked.
          </li>
          <li>Shopping lists and meal plans, where you use them.</li>
        </ul>

        <h3>Health and diet information (private to you)</h3>
        <ul>
          <li>Diet pattern, food exclusions and allergens you set.</li>
          <li>Nutrition targets (for example calories and macros) and your food log.</li>
        </ul>
        <p>
          We treat this as sensitive information. It is never used for advertising, never sold,
          never included in analytics events, and not used to train models unless you separately opt
          in.
        </p>

        <h3>How you use suggestions</h3>
        <ul>
          <li>
            Which suggestions were shown, saved, hidden, skipped or cooked, used to improve your
            suggestions. Personalisation from this history only runs with your consent.
          </li>
        </ul>

        <h3>Device and security</h3>
        <ul>
          <li>
            Push notification tokens and your notification preferences, if you allow notifications.
          </li>
          <li>
            Device integrity checks (Apple App Attest / Google Play Integrity results) to protect
            against abuse.
          </li>
          <li>Security and audit logs, such as sign-in events and staff actions.</li>
        </ul>

        <h2 id="consent">Your consent choices</h2>
        <p>You choose each of these separately in the app, and can change them at any time:</p>
        <ul>
          <li>
            <strong>Product analytics</strong>: pseudonymous usage events that help us fix and
            improve the app. Events never contain food, nutrient, receipt or free-text content.
          </li>
          <li>
            <strong>Personalisation</strong>: using your cooking and saving history to tailor
            suggestions.
          </li>
          <li>
            <strong>Model training</strong>: including your de-identified activity in data used to
            train our suggestion models.
          </li>
          <li>
            <strong>Marketing email</strong>: occasional news about CookCircle.
          </li>
        </ul>
        <p>All four are off by default.</p>

        <h2 id="no-tracking">No tracking, no ads</h2>
        <p>
          We don&apos;t show ads, don&apos;t use advertising identifiers, and don&apos;t track you
          across other companies&apos; apps or websites. This website uses no analytics or
          advertising cookies; the only cookies are the ones that keep you signed in.
        </p>

        <h2 id="sharing">Who we share data with</h2>
        <p>
          We use service providers to run CookCircle. They process data only on our instructions.
          Some are optional and turned off unless configured:
        </p>
        <ul>
          <li>Supabase (sign-in and database) and Amazon Web Services (hosting and storage).</li>
          <li>Email delivery for sign-in codes and, with consent, marketing email.</li>
          <li>Apple and Google push notification services, via Expo.</li>
          <li>
            Product analytics (PostHog), only with your analytics consent. [To confirm: hosting
            region and whether events are processed outside Canada.]
          </li>
          <li>
            An AI provider (Anthropic) to write short explanations of suggestions. These requests
            don&apos;t include your food log or nutrition targets.
          </li>
          <li>Crash and error reporting, with personal data removed.</li>
        </ul>
        <p>We do not sell personal information.</p>

        <h2 id="where">Where your data is stored</h2>
        <p>
          We intend to host CookCircle&apos;s database and servers in Canada (AWS and Supabase in
          the Montréal region). Some service providers above may process limited data in other
          countries; we will list them here before launch. [To confirm with counsel.]
        </p>

        <h2 id="rights">Your rights: access, export and deletion</h2>
        <ul>
          <li>
            <strong>Export</strong>: request a machine-readable copy of your data in the app under
            Settings. Downloads require you to be signed in.
          </li>
          <li>
            <strong>Delete</strong>: delete your account in the app, or{' '}
            <Link href="/account/delete">on the web</Link>. Deletion is scheduled after a 7-day
            grace period during which you can cancel. Then we delete your private data (food log,
            targets, preferences, saved recipes and history) and remove your sign-in. If you share a
            household, it passes to the next member; a household of one is deleted with its pantry.
          </li>
          <li>
            We keep a minimal record of consent choices and security audit events as evidence of
            lawful processing. [Retention period to be set with counsel; proposed 2 years.]
          </li>
          <li>
            You can also ask us to correct your information, or tell us you disagree with how we
            handle it.
          </li>
        </ul>

        <h2 id="retention">How long we keep data</h2>
        <p>
          We keep account data while your account is active. Operational logs are kept for about 30
          days and security audit records for about 180 days. Backups roll over on a fixed schedule,
          so deleted data may remain in encrypted backups for a limited time before it expires.
          [Exact periods to be confirmed.]
        </p>

        <h2 id="children">Children</h2>
        <p>
          CookCircle is not intended for children. We ask you to confirm your age when you create an
          account. [Minimum age to be confirmed with counsel.]
        </p>

        <h2 id="security">Security</h2>
        <p>
          We encrypt data in transit, separate each person&apos;s private data at the database
          level, require two-factor authentication for staff, and log staff access.
        </p>

        <h2 id="contact">Contact</h2>
        <p>
          Questions or requests: <a href={`mailto:${contact}`}>{contact}</a>. If you&apos;re not
          satisfied with our answer, you can contact the Office of the Privacy Commissioner of
          Canada or your provincial privacy regulator.
        </p>
      </article>
    </PublicShell>
  );
}
