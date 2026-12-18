import type { ComponentChildren } from 'preact';
import { Modal } from './Modal';
import { buttonClass } from './ui';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  children: ComponentChildren;
  confirmLabel: string;
  /** Styles the confirm button as destructive. */
  danger?: boolean;
  busy?: boolean;
  error?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Our own confirmation dialog, in place of the browser's confirm(). */
export function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel,
  danger = false,
  busy = false,
  error,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  return (
    <Modal open={open} title={title} onClose={onCancel} locked={busy}>
      <div class="text-body-md text-on-surface-variant">{children}</div>
      {error && (
        <p role="alert" class="text-body-sm text-error">
          {error}
        </p>
      )}
      <div class="flex justify-end gap-3">
        {/* The safe choice gets the focus. */}
        <button
          type="button"
          class={buttonClass('ghost')}
          onClick={onCancel}
          disabled={busy}
          autofocus
        >
          Cancelar
        </button>
        <button
          type="button"
          class={buttonClass(danger ? 'danger' : 'primary')}
          onClick={onConfirm}
          disabled={busy}
        >
          {busy ? 'Un momento…' : confirmLabel}
        </button>
      </div>
    </Modal>
  );
}
