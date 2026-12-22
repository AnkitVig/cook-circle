import Link from 'next/link';

import { StoreLinks } from '@/components/StoreLinks';
import { PublicShell } from '@/components/SiteChrome';

export default function Home() {
  return (
    <PublicShell>
      <section className="hero" aria-labelledby="hero-title">
        <h1 id="hero-title">Cook with what you have. Share the kitchen, not your diary.</h1>
        <p className="lead prose">
          CookCircle keeps a shared household pantry, suggests dishes you can make right now, and
          lets each person keep a private calorie and macro log that nobody else in the household
          can see.
        </p>
        <StoreLinks />
      </section>

      <section aria-labelledby="features-title">
        <h2 id="features-title" className="visually-hidden">
          What CookCircle does
        </h2>
        <ul className="grid" role="list">
          <li className="card">
            <h3>A pantry the whole household shares</h3>
            <p>
              Add groceries once and everyone sees what&apos;s in stock. Quantities stay unknown
              until you tell us, so the app never guesses.
            </p>
          </li>
          <li className="card">
            <h3>Suggestions that respect your diet</h3>
            <p>
              Allergies, exclusions and diet patterns are hard rules checked in code, never left to
              an AI. Suggestions favour what you already have and what needs using soon.
            </p>
          </li>
          <li className="card">
            <h3>Private nutrition logs</h3>
            <p>
              Your targets and what you eat are yours alone. Cooking a meal never logs that you ate
              it, and no one else in your household sees your numbers.
            </p>
          </li>
          <li className="card">
            <h3>No ads, no tracking</h3>
            <p>
              We don&apos;t sell data or show ads. Optional analytics and personalisation only run
              with your consent, and you can export or delete your account at any time.
            </p>
          </li>
        </ul>
      </section>

      <section aria-labelledby="help-title">
        <h2 id="help-title">Your data, your choice</h2>
        <p className="prose">
          Read the <Link href="/legal/privacy">privacy policy</Link> or the{' '}
          <Link href="/legal/terms">terms of use</Link>. You can delete your account in the app
          under Settings, or <Link href="/account/delete">on the web</Link>.
        </p>
      </section>
    </PublicShell>
  );
}
