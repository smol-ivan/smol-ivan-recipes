import type { Ingredient } from '../../types/recipe';
import { IngredientPicker } from './IngredientPicker';
import {
  emptyIngredient,
  MASS_AND_VOLUME_UNITS,
  withAmountChange,
  type IngredientRow,
} from './recipe-form-model';
import { buttonClass, Icon, inputClass, moved, removed, RowControls } from './ui';

export interface RowProblem {
  message: string;
  /** Set when the problem is a unit the ingredient cannot convert: offers to add it. */
  unit?: string;
  ingredientId?: number;
}

interface IngredientRowsProps {
  rows: IngredientRow[];
  onChange: (rows: IngredientRow[]) => void;
  catalog: Map<number, Ingredient>;
  /** Grams the API worked out for each row (by key), from the last preview. */
  computedGrams: Record<string, number>;
  problems: Record<string, RowProblem>;
  onCreateIngredient: (rowKey: string, name: string) => void;
  onEditIngredient: (ingredientId: number, unit?: string) => void;
}

const smallInput = inputClass.replace('h-9', 'h-8');

export function IngredientRows({
  rows,
  onChange,
  catalog,
  computedGrams,
  problems,
  onCreateIngredient,
  onEditIngredient,
}: IngredientRowsProps) {
  const groups = [...new Set(rows.map((row) => row.group.trim()).filter(Boolean))];

  function update(index: number, row: IngredientRow) {
    onChange(rows.map((current, i) => (i === index ? row : current)));
  }

  return (
    <div class="flex flex-col gap-3">
      <datalist id="ingredient-groups">
        {groups.map((group) => (
          <option key={group} value={group} />
        ))}
      </datalist>

      {rows.map((row, index) => {
        const problem = problems[row.key];
        const ingredient = row.ingredientId === null ? undefined : catalog.get(row.ingredientId);
        const units = [
          ...MASS_AND_VOLUME_UNITS,
          ...(ingredient?.unit_conversions.map((c) => c.unit) ?? []),
        ];
        const computed = computedGrams[row.key];
        const n = index + 1;
        // A line of an AI proposal whose ingredient is not in the catalogue yet.
        const toCreate = row.ingest?.status === 'unmatched' && row.ingredientId === null;
        // ...or whose amount could not be converted to grams, until the API converts it.
        const toConvert =
          row.ingest?.status === 'unit_missing' && computed === undefined && row.grams === '';

        return (
          <div
            key={row.key}
            class={`flex flex-col gap-2 rounded border p-3 ${problem ? 'border-error' : toCreate || toConvert ? 'border-amber-500 bg-amber-500/5' : 'border-outline-variant'}`}
          >
            <div class="flex flex-wrap items-start gap-2">
              <span class="mt-2 w-5 font-mono text-label-md text-outline">{n}</span>
              <div class="min-w-48 flex-1">
                <IngredientPicker
                  label={`Ingrediente ${n}`}
                  value={row.ingredientName}
                  invalid={problem !== undefined && row.ingredientId === null}
                  onSelect={(picked) =>
                    update(
                      index,
                      withAmountChange(row, {
                        ingredientId: picked.id,
                        ingredientName: picked.name,
                      }),
                    )
                  }
                  onClear={() =>
                    update(index, withAmountChange(row, { ingredientId: null, ingredientName: '' }))
                  }
                  onCreate={(name) => onCreateIngredient(row.key, name)}
                />
              </div>
              <input
                class={`${inputClass} w-20`}
                aria-label={`Cantidad ${n}`}
                placeholder="cant."
                type="number"
                min="0.01"
                step="0.01"
                inputMode="decimal"
                value={row.quantity}
                onInput={(e) =>
                  update(index, withAmountChange(row, { quantity: e.currentTarget.value }))
                }
              />
              <input
                class={`${inputClass} w-28`}
                aria-label={`Unidad ${n}`}
                aria-invalid={problem?.unit !== undefined || undefined}
                placeholder="unidad"
                list={`units-${row.key}`}
                value={row.unit}
                onInput={(e) =>
                  update(index, withAmountChange(row, { unit: e.currentTarget.value }))
                }
              />
              <datalist id={`units-${row.key}`}>
                {units.map((unit) => (
                  <option key={unit} value={unit} />
                ))}
              </datalist>
              <div class="flex w-28 items-center gap-1">
                <input
                  class={`${inputClass} w-full`}
                  aria-label={`Gramos ${n}`}
                  title="Gramos. Déjalo vacío para que el API convierta la cantidad y la unidad."
                  placeholder={computed === undefined ? 'g' : `≈ ${computed}`}
                  type="number"
                  min="0.01"
                  step="0.01"
                  inputMode="decimal"
                  value={row.grams}
                  onInput={(e) =>
                    update(index, {
                      ...row,
                      grams: e.currentTarget.value,
                      gramsSource: 'manual',
                    })
                  }
                />
                <span class="font-mono text-label-md text-outline">g</span>
              </div>
              <RowControls
                index={index}
                count={rows.length}
                what="ingrediente"
                onMove={(delta) => onChange(moved(rows, index, delta))}
                onRemove={() => onChange(removed(rows, index))}
              />
            </div>

            <div class="flex flex-wrap items-center gap-2 pl-7">
              <input
                class={`${smallInput} min-w-40 flex-1`}
                aria-label={`Nota ${n}`}
                placeholder="nota (picado, en cubos…)"
                value={row.note}
                onInput={(e) => update(index, { ...row, note: e.currentTarget.value })}
              />
              <input
                class={`${smallInput} w-40`}
                aria-label={`Grupo ${n}`}
                placeholder="grupo (Salsa, Base…)"
                list="ingredient-groups"
                value={row.group}
                onInput={(e) => update(index, { ...row, group: e.currentTarget.value })}
              />
              <label class="inline-flex items-center gap-1.5 text-body-sm text-secondary">
                <input
                  type="checkbox"
                  class="accent-primary"
                  checked={row.optional}
                  onChange={(e) => update(index, { ...row, optional: e.currentTarget.checked })}
                />
                Opcional
              </label>
              <label
                class="inline-flex items-center gap-1.5 text-body-sm text-secondary"
                title="Se cuela o se desecha: se compra, pero no cuenta en la nutrición"
              >
                <input
                  type="checkbox"
                  class="accent-primary"
                  checked={row.discarded}
                  onChange={(e) => update(index, { ...row, discarded: e.currentTarget.checked })}
                />
                Se desecha
              </label>
              {row.ingredientId !== null && (
                <button
                  type="button"
                  class="ml-auto inline-flex items-center gap-1 font-mono text-label-sm uppercase tracking-wider text-secondary hover:text-primary"
                  onClick={() => row.ingredientId !== null && onEditIngredient(row.ingredientId)}
                >
                  <Icon name="tune" class="text-sm" />
                  Editar ingrediente
                </button>
              )}
            </div>

            {toCreate && (
              <div class="flex flex-wrap items-center gap-3 pl-7">
                <p class="text-label-md text-on-surface">
                  <Icon name="auto_awesome" class="text-amber-600" /> «{row.ingredientName}» no está
                  en el catálogo; se creará como «{row.ingest?.canonicalName}».
                  {row.ingest?.estimate
                    ? ' Búscalo en USDA al crearlo; la IA sugiere nutrientes solo como respaldo.'
                    : ' Créalo o elige uno parecido.'}
                </p>
                <button
                  type="button"
                  class="font-mono text-label-sm uppercase tracking-wider text-primary hover:underline"
                  onClick={() =>
                    onCreateIngredient(row.key, row.ingest?.canonicalName ?? row.ingredientName)
                  }
                >
                  Crear ingrediente
                </button>
              </div>
            )}

            {toConvert && (
              <p class="pl-7 text-label-md text-on-surface">
                <Icon name="auto_awesome" class="text-amber-600" />{' '}
                {row.quantity
                  ? `La IA leyó ${row.quantity} ${row.unit || '(sin unidad)'}, pero «${row.ingredientName}» no tiene esa conversión a gramos.`
                  : 'La receta no da una cantidad para este ingrediente.'}{' '}
                Corrige la cantidad y la unidad, o escribe los gramos.
              </p>
            )}

            {problem && (
              <div class="flex flex-wrap items-center gap-3 pl-7">
                <p class="text-label-md text-error">{problem.message}</p>
                {problem.unit !== undefined && problem.ingredientId !== undefined && (
                  <button
                    type="button"
                    class="font-mono text-label-sm uppercase tracking-wider text-primary hover:underline"
                    onClick={() =>
                      problem.ingredientId !== undefined &&
                      onEditIngredient(problem.ingredientId, problem.unit)
                    }
                  >
                    Agregar «{problem.unit}» al ingrediente
                  </button>
                )}
              </div>
            )}
          </div>
        );
      })}

      <button
        type="button"
        class={`${buttonClass('ghost')} self-start`}
        onClick={() => onChange([...rows, emptyIngredient()])}
      >
        <Icon name="add" />
        Agregar ingrediente
      </button>
      <p class="text-label-md text-outline">
        Escribe la cantidad y la unidad como en la receta; el API calcula los gramos. Escribe los
        gramos solo si la unidad no tiene conversión.
      </p>
    </div>
  );
}
