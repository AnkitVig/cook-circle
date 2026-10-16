import type { Metadata } from 'next';

export const metadata: Metadata = { title: 'Mapping review' };

// TODO(mappings): nutrition mapping review queue (nutrition_reviewer role) lands with its API
// endpoints on a separate branch. Keep all calls server-side via staffApi() like the other pages.
export default function MappingsPage() {
  return (
    <div className="stack narrow">
      <h1>Mapping review</h1>
      <p className="alert alert--info" role="status">
        Coming soon: reviewing ingredient-to-nutrition mappings and unit conversions before they are
        used. The API endpoints for this are being built separately.
      </p>
    </div>
  );
}
