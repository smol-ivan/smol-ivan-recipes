import type { ComponentChildren } from 'preact';
import { useEffect, useId, useRef } from 'preact/hooks';

interface ModalProps {
  open: boolean;
  title: string;
  /** Called on Esc, on a click outside the box, or by the caller's own buttons. */
  onClose: () => void;
  /** While true, Esc and outside clicks do nothing (for example during a request). */
  locked?: boolean;
  wide?: boolean;
  children: ComponentChildren;
}

/**
 * A modal on the native <dialog> element: showModal() traps the focus, makes the rest of the page
 * inert and returns the focus to the opener on close.
 */
export function Modal({
  open,
  title,
  onClose,
  locked = false,
  wide = false,
  children,
}: ModalProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      class={`m-auto w-[calc(100%-2rem)] ${wide ? 'max-w-2xl' : 'max-w-md'} rounded-lg border border-outline-variant bg-surface-container-lowest p-0 text-on-surface shadow-xl backdrop:bg-on-surface/40`}
      onCancel={(event) => {
        event.preventDefault();
        if (!locked) onClose();
      }}
      onClick={(event) => {
        // A click on the backdrop lands on the <dialog> itself.
        if (event.target === ref.current && !locked) onClose();
      }}
    >
      {open && (
        <div class="flex flex-col gap-5 p-6">
          <h2 id={titleId} class="font-mono text-headline-md text-on-surface">
            {title}
          </h2>
          {children}
        </div>
      )}
    </dialog>
  );
}
