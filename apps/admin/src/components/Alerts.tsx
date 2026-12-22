type Problem = { title: string; status?: number; code?: string; detail?: string };

/**
 * Shows an API problem's title clearly; announced to screen readers. Staff pages also show
 * detail, status and code for debugging; `publicView` shows only the user-facing title.
 */
export function ProblemAlert({
  problem,
  context,
  publicView,
}: {
  problem: Problem;
  context?: string;
  publicView?: boolean;
}) {
  return (
    <div className="alert alert--error" role="alert">
      <p className="alert__title">
        {context ? `${context}: ` : ''}
        {problem.title}
      </p>
      {publicView ? null : problem.detail ? <p>{problem.detail}</p> : null}
      {!publicView && problem.status ? (
        <p className="hint">
          Status {problem.status}
          {problem.code ? ` · ${problem.code}` : ''}
        </p>
      ) : null}
    </div>
  );
}

export function FormMessages({ error, message }: { error?: string; message?: string }) {
  return (
    <div aria-live="polite">
      {error ? (
        <p className="alert alert--error" role="alert">
          {error}
        </p>
      ) : null}
      {message ? <p className="alert alert--success">{message}</p> : null}
    </div>
  );
}
