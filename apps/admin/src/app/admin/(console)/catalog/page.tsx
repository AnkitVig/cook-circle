import type { Metadata } from 'next';

export const metadata: Metadata = { title: 'Catalog' };

// TODO(catalog): recipe and ingredient editing (editor role) lands with the catalog admin
// endpoints on a separate branch. Keep all calls server-side via staffApi() like the other pages.
export default function CatalogPage() {
  return (
    <div className="stack narrow">
      <h1>Catalog</h1>
      <p className="alert alert--info" role="status">
        Coming soon: editing recipes and ingredients for the published catalog. The API endpoints
        for this are being built separately.
      </p>
    </div>
  );
}
