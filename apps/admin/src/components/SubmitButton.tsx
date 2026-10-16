'use client';

import { useFormStatus } from 'react-dom';

type Props = {
  children: React.ReactNode;
  pendingLabel?: string;
  variant?: 'primary' | 'secondary' | 'danger' | 'link';
  name?: string;
  value?: string;
  formNoValidate?: boolean;
};

export function SubmitButton({
  children,
  pendingLabel,
  variant = 'primary',
  name,
  value,
  formNoValidate,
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
      disabled={pending}
      aria-disabled={pending}>
      {pending && pendingLabel ? pendingLabel : children}
    </button>
  );
}
