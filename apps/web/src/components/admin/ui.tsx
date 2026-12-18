/** Small shared pieces of the admin forms: class names, labelled fields and list helpers. */
import type { ComponentChildren } from 'preact';

type ButtonKind = 'primary' | 'ghost' | 'danger' | 'icon';

const buttonBase =
  'inline-flex items-center justify-center gap-1.5 rounded font-mono text-label-md uppercase tracking-wider transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-50';

const buttonKinds: Record<ButtonKind, string> = {
  primary: 'h-9 px-4 bg-primary text-on-primary hover:opacity-90',
  ghost: 'h-9 px-4 border border-outline-variant text-on-surface hover:bg-surface-container',
  danger: 'h-9 px-4 bg-error text-on-error hover:opacity-90',
  icon: 'size-8 border border-transparent text-secondary hover:border-outline-variant hover:text-on-surface',
};

export function buttonClass(kind: ButtonKind): string {
  return `${buttonBase} ${buttonKinds[kind]}`;
}

export const inputClass =
  // No width: a Field stretches it; rows set their own (w-20, flex-1…).
  'h-9 min-w-0 rounded border border-outline-variant bg-surface-container-lowest px-3 text-body-sm text-on-surface placeholder:text-outline focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary aria-[invalid=true]:border-error';

export const textareaClass = inputClass.replace('h-9', 'min-h-20 py-2');

export const labelClass = 'font-mono text-label-sm uppercase tracking-widest text-secondary';

interface FieldProps {
  label: string;
  hint?: string;
  error?: string | null;
  class?: string;
  children: ComponentChildren;
}

/** A label wrapping its control, so the control needs no id. */
export function Field({ label, hint, error, class: className = '', children }: FieldProps) {
  return (
    <label class={`flex flex-col gap-1.5 ${className}`}>
      <span class={labelClass}>{label}</span>
      {children}
      {hint && !error && <span class="text-label-md text-outline">{hint}</span>}
      {error && <span class="text-label-md text-error">{error}</span>}
    </label>
  );
}

export function Icon({ name, class: className = '' }: { name: string; class?: string }) {
  return (
    <span class={`material-symbols-outlined text-base ${className}`} aria-hidden="true">
      {name}
    </span>
  );
}

/** The list with the item at ``index`` moved by ``delta`` places (no-op past the ends). */
export function moved<T>(items: T[], index: number, delta: number): T[] {
  const target = index + delta;
  if (target < 0 || target >= items.length) return items;
  const copy = [...items];
  const [item] = copy.splice(index, 1);
  copy.splice(target, 0, item);
  return copy;
}

export function replaced<T>(items: T[], index: number, changes: Partial<T>): T[] {
  return items.map((item, i) => (i === index ? { ...item, ...changes } : item));
}

export function removed<T>(items: T[], index: number): T[] {
  return items.filter((_, i) => i !== index);
}

let counter = 0;
/** A key for list rows that have no id of their own. */
export function rowKey(): string {
  counter += 1;
  return `row-${counter}`;
}

interface RowControlsProps {
  index: number;
  count: number;
  what: string;
  onMove: (delta: number) => void;
  onRemove: () => void;
}

/** Up, down and remove buttons for a row of a reorderable list. */
export function RowControls({ index, count, what, onMove, onRemove }: RowControlsProps) {
  return (
    <div class="flex items-center gap-0.5">
      <button
        type="button"
        class={buttonClass('icon')}
        onClick={() => onMove(-1)}
        disabled={index === 0}
        aria-label={`Subir ${what} ${index + 1}`}
        title="Subir"
      >
        <Icon name="arrow_upward" />
      </button>
      <button
        type="button"
        class={buttonClass('icon')}
        onClick={() => onMove(1)}
        disabled={index === count - 1}
        aria-label={`Bajar ${what} ${index + 1}`}
        title="Bajar"
      >
        <Icon name="arrow_downward" />
      </button>
      <button
        type="button"
        class={`${buttonClass('icon')} hover:text-error`}
        onClick={onRemove}
        aria-label={`Quitar ${what} ${index + 1}`}
        title="Quitar"
      >
        <Icon name="close" />
      </button>
    </div>
  );
}

/** null for an empty input, otherwise the number (NaN stays NaN for the caller to reject). */
export function numberOrNull(value: string): number | null {
  return value.trim() === '' ? null : Number(value);
}

export function textOrNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === '' ? null : trimmed;
}

/** The text to show for a failed request. */
export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
