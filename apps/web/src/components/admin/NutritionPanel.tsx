import type { RecipeNutrition } from '../../types/recipe';
import { labelClass } from './ui';

export type PreviewState =
  | { kind: 'idle' }
  | { kind: 'loading' }
  | { kind: 'ready'; nutrition: RecipeNutrition }
  | { kind: 'error'; message: string };

const rows = [
  { key: 'kcal', label: 'Energía', unit: 'kcal' },
  { key: 'protein_g', label: 'Proteína', unit: 'g' },
  { key: 'carbs_g', label: 'Carbohidratos', unit: 'g' },
  { key: 'fat_g', label: 'Grasa', unit: 'g' },
  { key: 'fiber_g', label: 'Fibra', unit: 'g' },
  { key: 'sugar_g', label: 'Azúcares', unit: 'g' },
  { key: 'sodium_mg', label: 'Sodio', unit: 'mg' },
] as const;

const numberFormat = new Intl.NumberFormat('es-MX', { maximumFractionDigits: 1 });

/**
 * Nutrition per serving while editing, exactly as POST /recipes/nutrition-preview returns it
 * (D7: computed by the API, never here). The last good values stay visible, dimmed, while a new
 * preview loads.
 */
export function NutritionPanel({
  state,
  last,
  servings,
  warnings,
}: {
  state: PreviewState;
  last: RecipeNutrition | null;
  servings: string;
  warnings: number;
}) {
  const shown = state.kind === 'ready' ? state.nutrition : last;
  const stale = state.kind !== 'ready';

  return (
    <section
      aria-labelledby="nutrition-heading"
      aria-busy={state.kind === 'loading'}
      class="flex flex-col gap-3 rounded border border-outline-variant bg-surface-container-lowest p-5"
    >
      <div class="flex items-baseline justify-between">
        <h2 id="nutrition-heading" class={labelClass}>
          Nutrición por porción
        </h2>
        <span class="font-mono text-label-sm text-outline" aria-live="polite">
          {state.kind === 'loading' ? 'Calculando…' : `${servings || '?'} porc.`}
        </span>
      </div>

      {shown ? (
        <dl class={`flex flex-col transition-opacity ${stale ? 'opacity-50' : ''}`}>
          {rows.map(({ key, label, unit }) => (
            <div
              key={key}
              class="flex items-baseline justify-between border-b border-surface-container py-1.5 last:border-0"
            >
              <dt class="text-body-sm text-secondary">{label}</dt>
              <dd class="font-mono text-body-sm text-on-surface">
                {numberFormat.format(shown.per_serving[key])}{' '}
                <span class="text-label-sm text-outline">{unit}</span>
              </dd>
            </div>
          ))}
          <div class="pt-2 font-mono text-label-sm text-outline">
            Receta completa: {numberFormat.format(shown.total.kcal)} kcal
          </div>
        </dl>
      ) : (
        <p class="text-body-sm text-outline">Agrega ingredientes para ver la nutrición.</p>
      )}

      {state.kind === 'error' && (
        <p role="alert" class="whitespace-pre-line text-label-md text-error">
          {state.message}
        </p>
      )}
      {warnings > 0 && state.kind !== 'error' && (
        <p class="text-label-md text-outline">
          {warnings === 1
            ? '1 ingrediente incompleto no cuenta todavía.'
            : `${warnings} ingredientes incompletos no cuentan todavía.`}
        </p>
      )}
      <p class="text-label-sm text-outline">
        Calculada por el API. Los opcionales y desechados no cuentan.
      </p>
    </section>
  );
}
