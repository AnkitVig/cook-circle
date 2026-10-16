/** Priority as a badge with its word always visible (never colour alone). */
export function PriorityBadge({ priority }: { priority: string }) {
  const cls =
    priority === 'urgent' ? 'badge--danger' : priority === 'high' ? 'badge--warn' : 'badge--off';
  return <span className={`badge ${cls}`}>{priority}</span>;
}

export function StatusBadge({ status }: { status: string }) {
  const cls =
    status === 'open' ? 'badge--warn' : status === 'actioned' ? 'badge--on' : 'badge--off';
  return <span className={`badge ${cls}`}>{status}</span>;
}
