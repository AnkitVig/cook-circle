/**
 * Page-level confirmation after a mutation that removes the item from view (its own form
 * unmounts, so an inline message would vanish). Actions redirect with `?notice=<code>`; only
 * known codes render, so the query string can't inject text.
 */
const NOTICES: Record<string, string> = {
  approved: 'Mapping approved. It is now the reviewed mapping for that ingredient and state.',
  rejected: 'Mapping rejected.',
  repointed:
    'Mapping re-pointed. A new reviewed mapping replaced the old one; published snapshots are unchanged.',
  withdrawn:
    'Recipe withdrawn. It no longer appears in recommendations, and its public page returns “no longer available”.',
};

export function Notice({ code }: { code: unknown }) {
  const text = typeof code === 'string' ? NOTICES[code] : undefined;
  if (!text) return null;
  return (
    <p className="alert alert--success" role="status">
      {text}
    </p>
  );
}
