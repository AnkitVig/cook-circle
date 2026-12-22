'use client';

import { useFormStatus } from 'react-dom';

type Props = {
  children: React.ReactNode;
  pendingLabel?: string;
  variant?: 'primary' | 'secondary' | 'danger' | 'link';
  name?: string;
  value?: string;
  formNoValidate?: boolean;
  /** Per-button action, for forms with two different submit actions. */
  formAction?: (formData: FormData) => void | Promise<void>;
};

export function SubmitButton({
  children,
  pendingLabel,
  variant = 'primary',
  name,
  value,
  formNoValidate,
  formAction,
}: Props) {
  const { pending } = useFormStatus();
  const cls = variant === 'primary' ? 'button' : `button button--${variant}`;
  return (
    <button
      type="submit"
      className={cls}
      name={name}
      value={value}
      formNoValidate={formNoValidate}
      formAction={formAction}
      disabled={pending}
      aria-disabled={pending}>
      {pending && pendingLabel ? pendingLabel : children}
    </button>
  );
}
