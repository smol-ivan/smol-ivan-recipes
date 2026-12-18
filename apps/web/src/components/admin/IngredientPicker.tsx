import { useEffect, useId, useRef, useState } from 'preact/hooks';
import { searchIngredients } from '../../lib/admin-api';
import type { Ingredient } from '../../types/recipe';
import { inputClass, messageOf } from './ui';

interface IngredientPickerProps {
  /** Name of the chosen ingredient, or "" for none. */
  value: string;
  label: string;
  invalid?: boolean;
  onSelect: (ingredient: Ingredient) => void;
  /** Typing clears the current choice until another one is picked. */
  onClear: () => void;
  /** Open the short form to create an ingredient with this name. */
  onCreate: (name: string) => void;
}

const SEARCH_DELAY_MS = 200;

/**
 * Autocomplete over GET /ingredients?q= (name or alias, ignoring case and accents). Follows the
 * ARIA combobox pattern: arrows move, Enter picks, Esc closes. The last option creates a new
 * ingredient.
 */
export function IngredientPicker({
  value,
  label,
  invalid,
  onSelect,
  onClear,
  onCreate,
}: IngredientPickerProps) {
  const [text, setText] = useState(value);
  const [open, setOpen] = useState(false);
  const [results, setResults] = useState<Ingredient[]>([]);
  const [active, setActive] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const listId = useId();
  const latest = useRef(0);

  // Follow the chosen ingredient when it changes from outside (load, create, reorder).
  useEffect(() => setText(value), [value]);

  useEffect(() => {
    if (!open) return;
    const query = text.trim();
    const request = ++latest.current;
    setLoading(true);
    const timer = setTimeout(() => {
      searchIngredients(query)
        .then((found) => {
          if (request !== latest.current) return;
          setResults(found);
          setActive(0);
          setError(null);
        })
        .catch((caught: unknown) => {
          if (request === latest.current) setError(messageOf(caught));
        })
        .finally(() => {
          if (request === latest.current) setLoading(false);
        });
    }, SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [text, open]);

  const query = text.trim();
  const exact = results.some((r) => r.name.toLowerCase() === query.toLowerCase());
  const offerCreate = query !== '' && !exact && !loading;
  const optionCount = results.length + (offerCreate ? 1 : 0);

  function choose(index: number) {
    if (index < results.length) {
      const ingredient = results[index];
      setText(ingredient.name);
      onSelect(ingredient);
    } else if (offerCreate) {
      onCreate(query);
    }
    setOpen(false);
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      if (!open) setOpen(true);
      else setActive((i) => Math.min(i + 1, optionCount - 1));
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (event.key === 'Enter' && open && optionCount > 0) {
      event.preventDefault();
      choose(active);
    } else if (event.key === 'Escape' && open) {
      // Keep Esc from also closing a surrounding dialog.
      event.stopPropagation();
      event.preventDefault();
      setOpen(false);
      setText(value);
    }
  }

  const optionId = (index: number) => `${listId}-${index}`;

  return (
    <div class="relative">
      <input
        class={`${inputClass} w-full`}
        role="combobox"
        aria-label={label}
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={open && optionCount > 0 ? optionId(active) : undefined}
        aria-invalid={invalid || undefined}
        placeholder="Buscar ingrediente…"
        autocomplete="off"
        value={text}
        onInput={(e) => {
          setText(e.currentTarget.value);
          setOpen(true);
          if (value) onClear();
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          // Let a click on an option land first.
          setTimeout(() => setOpen(false), 150);
        }}
        onKeyDown={onKeyDown}
      />
      {open && (
        <ul
          id={listId}
          role="listbox"
          aria-label={`Resultados para ${label}`}
          class="absolute left-0 right-0 top-full z-30 mt-1 max-h-72 overflow-y-auto rounded border border-outline-variant bg-surface-container-lowest py-1 shadow-lg"
        >
          {error && <li class="px-3 py-2 text-body-sm text-error">{error}</li>}
          {!error && loading && results.length === 0 && (
            <li class="px-3 py-2 text-body-sm text-outline">Buscando…</li>
          )}
          {!error && !loading && optionCount === 0 && (
            <li class="px-3 py-2 text-body-sm text-outline">Escribe para buscar.</li>
          )}
          {results.map((ingredient, index) => (
            <li
              key={ingredient.id}
              id={optionId(index)}
              role="option"
              aria-selected={index === active}
              class={`flex cursor-pointer items-baseline justify-between gap-3 px-3 py-2 text-body-sm ${index === active ? 'bg-surface-container' : ''}`}
              onMouseDown={(e) => e.preventDefault()}
              onMouseEnter={() => setActive(index)}
              onClick={() => choose(index)}
            >
              <span class="text-on-surface">{ingredient.name}</span>
              <span class="font-mono text-label-sm text-outline">{ingredient.category}</span>
            </li>
          ))}
          {offerCreate && (
            <li
              id={optionId(results.length)}
              role="option"
              aria-selected={active === results.length}
              class={`cursor-pointer border-t border-surface-container px-3 py-2 text-body-sm text-primary ${active === results.length ? 'bg-surface-container' : ''}`}
              onMouseDown={(e) => e.preventDefault()}
              onMouseEnter={() => setActive(results.length)}
              onClick={() => choose(results.length)}
            >
              + Crear ingrediente «{query}»
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
