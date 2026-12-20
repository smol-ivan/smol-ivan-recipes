import { useState } from 'preact/hooks';
import { AdminApiError, searchUsda } from '../../lib/admin-api';
import type { UsdaFood } from '../../types/recipe';
import { buttonClass, Icon, inputClass, labelClass, messageOf } from './ui';

/** What the user should do about a failure of the USDA proxy, by the status the API answers. */
function usdaMessage(error: unknown): string {
  if (error instanceof AdminApiError) {
    switch (error.status) {
      case 503:
        return 'La búsqueda en USDA no está configurada: falta USDA_API_KEY en el API.';
      case 429:
        return 'Se alcanzó el límite de peticiones de USDA. Espera un rato e intenta de nuevo.';
      case 504:
        return 'USDA tardó demasiado en responder. Intenta de nuevo.';
      case 502:
        return `USDA rechazó la petición o no está disponible (${error.message}).`;
    }
  }
  return messageOf(error);
}

const macros = [
  { key: 'kcal', label: 'kcal', unit: '' },
  { key: 'protein_g', label: 'P', unit: ' g' },
  { key: 'carbs_g', label: 'C', unit: ' g' },
  { key: 'fat_g', label: 'G', unit: ' g' },
] as const;

interface UsdaPanelProps {
  /** English search text to start with, for example the AI's search_name_en. */
  initialQuery?: string;
  /** The fdc_id of the food already chosen, to mark it in the results. */
  selectedId?: string | null;
  onPick: (food: UsdaFood) => void;
}

/**
 * Search USDA FoodData Central (through the API: the key never reaches the browser) and pick a
 * food. A nutrient USDA does not report shows as "sin dato"; it is never shown as 0.
 */
export function UsdaPanel({ initialQuery = '', selectedId = null, onPick }: UsdaPanelProps) {
  const [query, setQuery] = useState(initialQuery);
  const [results, setResults] = useState<UsdaFood[] | null>(null);
  const [searchedFor, setSearchedFor] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function search() {
    const text = query.trim();
    if (text.length < 2) return;
    setBusy(true);
    setError(null);
    try {
      setResults(await searchUsda(text));
      setSearchedFor(text);
    } catch (caught) {
      setResults(null);
      setError(usdaMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      aria-labelledby="usda-heading"
      class="flex flex-col gap-3 rounded border border-outline-variant bg-surface-container-low p-4"
    >
      <h3 id="usda-heading" class={labelClass}>
        Buscar en USDA
      </h3>
      {/* Not a <form>: this panel lives inside the ingredient form. */}
      <div role="search" class="flex flex-col gap-1">
        <div class="flex gap-2">
          <input
            class={`${inputClass} flex-1`}
            type="search"
            aria-label="Buscar en USDA (en inglés)"
            aria-describedby="usda-help"
            placeholder="tomato, chicken breast, corn tortilla…"
            value={query}
            maxLength={100}
            onInput={(e) => setQuery(e.currentTarget.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                void search();
              }
            }}
          />
          <button
            type="button"
            class={buttonClass('ghost')}
            onClick={() => void search()}
            disabled={busy || query.trim().length < 2}
          >
            <Icon name="search" />
            {busy ? 'Buscando…' : 'Buscar'}
          </button>
        </div>
        <p id="usda-help" class="text-label-md text-outline">
          Escribe la búsqueda en <strong>inglés</strong> (tomato, no jitomate). Valores por 100 g de
          alimentos genéricos (Foundation y SR Legacy).
        </p>
      </div>

      {error && (
        <p role="alert" class="text-body-sm text-error">
          {error}
        </p>
      )}
      {results && results.length === 0 && (
        <p role="status" class="text-body-sm text-outline">
          USDA no encontró «{searchedFor}». Prueba con otro nombre en inglés.
        </p>
      )}
      {results && results.length > 0 && (
        <ul class="flex max-h-72 flex-col divide-y divide-surface-container overflow-y-auto">
          {results.map((food) => {
            const chosen = selectedId === String(food.fdc_id);
            return (
              <li key={food.fdc_id} class="flex items-start justify-between gap-3 py-2">
                <div class="min-w-0">
                  <p class="text-body-sm text-on-surface">
                    {food.description}{' '}
                    <span class="font-mono text-label-sm text-outline">
                      {food.data_type} · {food.fdc_id}
                    </span>
                  </p>
                  <p class="font-mono text-label-md text-secondary">
                    {macros.map(({ key, label, unit }, index) => (
                      <span key={key}>
                        {index > 0 && ' · '}
                        {label}{' '}
                        {food[key] == null ? (
                          <span class="text-amber-600">sin dato</span>
                        ) : (
                          `${food[key]}${unit}`
                        )}
                      </span>
                    ))}
                  </p>
                </div>
                <button
                  type="button"
                  class={buttonClass(chosen ? 'ghost' : 'primary')}
                  onClick={() => onPick(food)}
                  aria-label={`Usar ${food.description}`}
                >
                  {chosen ? 'Elegido' : 'Usar'}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
