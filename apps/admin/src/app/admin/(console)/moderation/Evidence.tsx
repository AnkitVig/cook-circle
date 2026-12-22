import { when } from '@/lib/moderation';

const RUNBOOK = 'docs/runbooks/csam-response.md';

type ChatMessage = {
  id?: unknown;
  sender?: unknown;
  body?: unknown;
  attachment?: unknown;
  deleted?: unknown;
  created_at?: unknown;
  reported?: unknown;
};

function str(v: unknown): string | null {
  return typeof v === 'string' && v.length > 0 ? v : null;
}

/**
 * Child-safety cases: the API withholds every piece of evidence, and this page says only that
 * it is restricted and how to escalate. Nothing about the content is fetched or rendered.
 */
export function RestrictedEvidence() {
  return (
    <section aria-labelledby="restricted-title" className="alert alert--error stack">
      <h2 id="restricted-title" className="alert__title">
        Restricted evidence: child safety
      </h2>
      <p>
        This case involves a child-safety report. Its content, snapshot and reporter details are
        restricted and are not shown in the console. Do not look for the content in the app, the
        database or storage, and do not copy, download or forward it.
      </p>
      <p>
        <strong>Escalation path:</strong>
      </p>
      <ol>
        <li>Escalate now to the trust &amp; safety lead on call (1 hour deadline).</li>
        <li>
          The lead follows the CSAM response runbook (<span className="mono">{RUNBOOK}</span>),
          including any mandatory report (Cybertip.ca; NCMEC if serving the US) and evidence
          preservation in the restricted bucket.
        </li>
        <li>
          Urgent reports are already hidden pending review. You can still record a decision below
          (remove, hide, warn or suspend posting) with a note; the content stays out of view.
          Restore and dismiss are not available here: only the lead, under the runbook, can clear a
          child-safety case.
        </li>
      </ol>
      <p className="hint">
        The runbook is a draft awaiting counsel’s sign-off; until then, escalate every case.
      </p>
    </section>
  );
}

/** Urgent but not restricted (for example self-harm): the content is shown, with escalation. */
export function UrgentEscalation({ reason }: { reason: string }) {
  return (
    <div className="alert alert--error" role="note" aria-labelledby="urgent-title">
      <p id="urgent-title" className="alert__title">
        Urgent case: 1 hour deadline
      </p>
      <p>
        The content was hidden automatically when reported, pending your review.{' '}
        {reason === 'self_harm'
          ? 'If someone may be at immediate risk, escalate to the trust & safety lead on call now. Members see crisis contacts (911, NEDIC) when they report.'
          : 'Escalate to the trust & safety lead on call if you cannot decide within the deadline.'}
      </p>
    </div>
  );
}

/**
 * The snapshot copied into the case when it opened. Text only: React escapes it, and chat
 * attachments are shown as a placeholder, never loaded. Unknown evidence keys are not rendered.
 */
export function Evidence({ evidence }: { evidence: Record<string, unknown> }) {
  const snapshot = str(evidence.snapshot);
  const chat = (evidence.chat_snapshot ?? null) as {
    conversation_kind?: unknown;
    messages?: unknown;
  } | null;
  const messages: ChatMessage[] = Array.isArray(chat?.messages)
    ? (chat.messages as ChatMessage[]).slice(0, 20)
    : [];
  const terms = Array.isArray(evidence.watchlist_terms)
    ? evidence.watchlist_terms.filter((t): t is string => typeof t === 'string')
    : [];
  const duplicateOf = str(evidence.near_duplicate_of);
  const similarity = typeof evidence.similarity === 'number' ? evidence.similarity : null;
  const workClaimed = str(evidence.work_claimed);
  const empty = !snapshot && messages.length === 0 && !terms.length && !duplicateOf && !workClaimed;

  return (
    <section aria-labelledby="evidence-title" className="stack">
      <h2 id="evidence-title">Evidence snapshot</h2>
      <p className="hint">
        Copied when the case opened. The live content may have changed or been removed since; it is
        not loaded here.
      </p>
      {empty ? <p className="muted">No content snapshot was stored for this case.</p> : null}
      {snapshot ? (
        <blockquote className="card snapshot" aria-label="Reported content as reported">
          {snapshot}
        </blockquote>
      ) : null}
      {messages.length ? (
        <div className="stack">
          <h3>
            Chat context
            {str(chat?.conversation_kind) ? ` (${str(chat?.conversation_kind)})` : ''}
          </h3>
          <ol className="stack" aria-label="Messages around the reported one">
            {messages.map((m, i) => (
              <li
                key={str(m.id) ?? i}
                className={`card${m.reported === true ? ' snapshot--reported' : ''}`}>
                <p className="hint">
                  {str(m.sender) ?? 'Unknown'} · {when(str(m.created_at))}
                  {m.reported === true ? (
                    <>
                      {' '}
                      · <strong>Reported message</strong>
                    </>
                  ) : null}
                </p>
                {m.deleted === true ? (
                  <p className="muted">Deleted</p>
                ) : (
                  <p className="snapshot">{str(m.body) ?? ''}</p>
                )}
                {m.attachment === true ? (
                  <p className="muted">Attachment (not shown in the console)</p>
                ) : null}
              </li>
            ))}
          </ol>
        </div>
      ) : null}
      {terms.length ? (
        <p>
          <span className="label">Diet-safety watch-list terms matched: </span>
          {terms.join(', ')}
        </p>
      ) : null}
      {duplicateOf ? (
        <p>
          <span className="label">Near-duplicate of recipe: </span>
          <span className="mono">{duplicateOf}</span>
          {similarity !== null ? ` (similarity ${similarity})` : ''}
        </p>
      ) : null}
      {workClaimed ? (
        <div>
          <p className="label">Work claimed in the rights notice</p>
          <blockquote className="card snapshot">{workClaimed}</blockquote>
        </div>
      ) : null}
    </section>
  );
}
