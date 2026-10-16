export function DraftBanner({ updated }: { updated: string }) {
  return (
    <aside className="draft-banner" role="note" aria-label="Draft notice">
      <p>
        <strong>Draft — requires legal review.</strong>
      </p>
      <p>
        This is a working template written by the product team. It has not been reviewed by a
        lawyer, is not yet in force, and will change before CookCircle launches. Template last
        updated {updated}.
      </p>
    </aside>
  );
}
