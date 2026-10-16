'use client';

import { useEffect, useId, useRef, useState } from 'react';

export type TypeaheadOption = { id: string; label: string; hint?: string };

type Props<T extends TypeaheadOption> = {
  label: string;
  placeholder?: string;
  search: (q: string) => Promise<T[]>;
  onPick: (option: T) => void;
  minChars?: number;
};

/**
 * Accessible combobox (WAI-ARIA 1.2 pattern): type to search, arrow keys to move, Enter to
 * pick, Escape to close. Searches run through a server action, so no token reaches the client.
 */
export function Typeahead<T extends TypeaheadOption>({
  label,
  placeholder,
  search,
  onPick,
  minChars = 1,
}: Props<T>) {
  const id = useId();
  const listId = `${id}-list`;
  const [q, setQ] = useState('');
  const [options, setOptions] = useState<T[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);

  useEffect(() => {
    const term = q.trim();
    if (term.length < minChars) return;
    const mine = ++seq.current;
    const timer = setTimeout(async () => {
      setBusy(true);
      try {
        const found = await search(term);
        if (mine === seq.current) {
          setOptions(found);
          setActive(found.length ? 0 : -1);
          setOpen(true);
        }
      } finally {
        if (mine === seq.current) setBusy(false);
      }
    }, 200);
    return () => clearTimeout(timer);
  }, [q, search, minChars]);

  function pick(option: T) {
    onPick(option);
    setQ('');
    setOptions([]);
    setOpen(false);
    setActive(-1);
  }

  const showList = open && q.trim().length >= minChars;

  return (
    <div className="field typeahead">
      <label htmlFor={`${id}-input`}>{label}</label>
      <input
        id={`${id}-input`}
        type="text"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && active >= 0 ? `${id}-opt-${active}` : undefined}
        autoComplete="off"
        placeholder={placeholder}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') {
            e.preventDefault();
            setOpen(true);
            setActive((a) => Math.min(a + 1, options.length - 1));
          } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            setActive((a) => Math.max(a - 1, 0));
          } else if (e.key === 'Enter') {
            if (showList && active >= 0 && options[active]) {
              e.preventDefault();
              pick(options[active]);
            }
          } else if (e.key === 'Escape') {
            setOpen(false);
          }
        }}
      />
      <span className="hint" aria-live="polite">
        {busy
          ? 'Searching…'
          : showList
            ? `${options.length} result${options.length === 1 ? '' : 's'}`
            : ''}
      </span>
      {showList && options.length > 0 ? (
        <ul id={listId} role="listbox" className="typeahead__list" aria-label={label}>
          {options.map((o, i) => (
            <li
              key={o.id}
              id={`${id}-opt-${i}`}
              role="option"
              aria-selected={i === active}
              className="typeahead__option"
              onMouseDown={(e) => {
                e.preventDefault();
                pick(o);
              }}>
              <span>{o.label}</span>
              {o.hint ? <span className="hint"> {o.hint}</span> : null}
            </li>
          ))}
        </ul>
      ) : (
        <ul id={listId} role="listbox" hidden aria-label={label} />
      )}
    </div>
  );
}
