import { useState } from 'preact/hooks';
import {
  createIngredient,
  deleteIngredient,
  recipesUsingIngredient,
  updateIngredient,
} from '../../lib/admin-api';
import type {
  EstimatedNutrition,
  Ingredient,
  IngredientCreate,
  IngredientSource,
  UsdaFood,
} from '../../types/recipe';
import { ConfirmDialog } from './ConfirmDialog';
import { Modal } from './Modal';
import { UsdaPanel } from './UsdaPanel';
import {
  buttonClass,
  Field,
  Icon,
  inputClass,
  labelClass,
  messageOf,
  numberOrNull,
  removed,
  replaced,
  rowKey,
} from './ui';

const nutrients = [
  { key: 'kcal', label: 'Energía', unit: 'kcal' },
  { key: 'protein_g', label: 'Proteína', unit: 'g' },
  { key: 'carbs_g', label: 'Carbohidratos', unit: 'g' },
  { key: 'fat_g', label: 'Grasa', unit: 'g' },
  { key: 'fiber_g', label: 'Fibra', unit: 'g' },
  { key: 'sugar_g', label: 'Azúcares', unit: 'g' },
  { key: 'sodium_mg', label: 'Sodio', unit: 'mg' },
] as const;

type NutrientKey = (typeof nutrients)[number]['key'];

interface ConversionRow {
  key: string;
  unit: string;
  grams: string;
}

interface IngredientFormProps {
  open: boolean;
  /** The ingredient to edit; null to create one. */
  ingredient: Ingredient | null;
  /** Name for a new ingredient, from the search text. */
  initialName?: string;
  /** A unit to add to the conversions, from a failed conversion. */
  initialUnit?: string;
  /** Nutrients per 100 g suggested by the AI for a new ingredient: shown as estimates to confirm. */
  estimate?: EstimatedNutrition | null;
  /** English name to prefill the USDA search with (the AI's search_name_en); empty if unknown. */
  searchName?: string | null;
  /** Categories already in use, offered as suggestions. */
  categories: string[];
  onSaved: (ingredient: Ingredient) => void;
  /** Called after the ingredient was deleted (only offered when editing one). */
  onDeleted?: (ingredient: Ingredient) => void;
  onClose: () => void;
}

/**
 * Create an ingredient or edit one: name, category, the 7 nutrients per 100 g, an optional density
 * and its unit conversions. The nutrients come from a USDA search (source "usda"), from the AI's
 * estimate when it is accepted as it is ("ai") or from the keyboard ("manual"). Nutrients that
 * came from USDA or Open Food Facts are read-only, so they never stop matching their source; the
 * ones USDA does not report ("sin dato") are typed by hand and the ingredient stays "usda".
 */
export function IngredientForm(props: IngredientFormProps) {
  return (
    <Modal
      open={props.open}
      title={props.ingredient ? `Editar «${props.ingredient.name}»` : 'Nuevo ingrediente'}
      onClose={props.onClose}
      wide
    >
      {/* Keyed so every opening starts from the ingredient's current values. */}
      <IngredientFields key={`${props.ingredient?.id ?? 'new'}-${String(props.open)}`} {...props} />
    </Modal>
  );
}

function IngredientFields({
  ingredient,
  initialName = '',
  initialUnit,
  estimate = null,
  searchName = null,
  categories,
  onSaved,
  onDeleted,
  onClose,
}: IngredientFormProps) {
  const [name, setName] = useState(ingredient?.name ?? initialName);
  const [category, setCategory] = useState(ingredient?.category ?? '');
  const [values, setValues] = useState<Record<NutrientKey, string>>(() => {
    const source = ingredient ?? estimate;
    const entries = nutrients.map(({ key }) => [key, source ? String(source[key]) : '']);
    return Object.fromEntries(entries) as Record<NutrientKey, string>;
  });
  // Estimated by the AI and not edited yet; the user has to confirm them before creating.
  const [estimated, setEstimated] = useState<Set<NutrientKey>>(
    () => new Set(ingredient || !estimate ? [] : nutrients.map(({ key }) => key)),
  );
  const [reviewed, setReviewed] = useState(false);
  // The USDA food picked in this dialog; USDA wins over the AI estimate, which stays as a reference.
  const [usda, setUsda] = useState<UsdaFood | null>(null);
  // Nutrients USDA does not report for the picked food: typed by hand, never defaulted to 0.
  const [missing, setMissing] = useState<Set<NutrientKey>>(new Set());
  const hasEstimate = !ingredient && estimate !== null && usda === null;
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [density, setDensity] = useState(
    ingredient?.density_g_per_ml == null ? '' : String(ingredient.density_g_per_ml),
  );
  const [conversions, setConversions] = useState<ConversionRow[]>(() => {
    const rows = (ingredient?.unit_conversions ?? []).map((c) => ({
      key: rowKey(),
      unit: c.unit,
      grams: String(c.grams),
    }));
    const wanted = initialUnit?.trim();
    if (wanted && !rows.some((row) => row.unit.toLowerCase() === wanted.toLowerCase())) {
      rows.push({ key: rowKey(), unit: wanted, grams: '' });
    }
    return rows;
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const nutrientsLocked =
    ingredient !== null &&
    ingredient.source !== 'manual' &&
    ingredient.source !== 'ai' &&
    usda === null;

  function pickUsda(food: UsdaFood) {
    const next = {} as Record<NutrientKey, string>;
    const absent = new Set<NutrientKey>();
    for (const { key } of nutrients) {
      const value = food[key];
      next[key] = value == null ? '' : String(value);
      if (value == null) absent.add(key);
    }
    setValues(next);
    setMissing(absent);
    setEstimated(new Set());
    setUsda(food);
  }

  /** The source of a new ingredient: USDA when one was picked, "ai" while the estimate is untouched. */
  function sourceForNew(): { source: IngredientSource; source_id?: string } {
    if (usda) return { source: 'usda', source_id: String(usda.fdc_id) };
    return { source: hasEstimate && estimated.size === nutrients.length ? 'ai' : 'manual' };
  }

  /** What changes in the source of an edited ingredient, if anything. */
  function sourceChange(current: Ingredient): { source?: IngredientSource; source_id?: string } {
    if (usda) return { source: 'usda', source_id: String(usda.fdc_id) };
    const changed = nutrients.some(({ key }) => Number(values[key]) !== Number(current[key]));
    // A reviewed estimate stops being "ai" once someone types a value.
    return current.source === 'ai' && changed ? { source: 'manual' } : {};
  }

  async function save(event: Event) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    const unitConversions = conversions
      .filter((row) => row.unit.trim() !== '' || row.grams.trim() !== '')
      .map((row) => ({ unit: row.unit.trim(), grams: Number(row.grams) }));
    const nutrientValues = Object.fromEntries(
      nutrients.map(({ key }) => [key, Number(values[key])]),
    ) as Record<NutrientKey, number>;
    try {
      const saved = ingredient
        ? await updateIngredient(ingredient.id, {
            name: name.trim(),
            category: category.trim(),
            ...(nutrientsLocked ? {} : nutrientValues),
            ...sourceChange(ingredient),
            density_g_per_ml: numberOrNull(density),
            unit_conversions: unitConversions,
          })
        : await createIngredient({
            name: name.trim(),
            category: category.trim(),
            ...nutrientValues,
            density_g_per_ml: numberOrNull(density),
            ...sourceForNew(),
            unit_conversions: unitConversions,
          } satisfies IngredientCreate);
      onSaved(saved);
    } catch (caught) {
      setError(
        (caught as { status?: number }).status === 409
          ? `Ya existe un ingrediente llamado «${name.trim()}».`
          : messageOf(caught),
      );
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!ingredient) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteIngredient(ingredient.id);
      setConfirmingDelete(false);
      onDeleted?.(ingredient);
    } catch (caught) {
      const using = recipesUsingIngredient(caught);
      setDeleteError(
        using.length > 0
          ? `No se puede borrar: lo usan ${using.map((r) => `«${r.title}»`).join(', ')}. ` +
              'Quítalo de esas recetas primero.'
          : messageOf(caught),
      );
    } finally {
      setDeleting(false);
    }
  }

  const categoryListId = `categories-${ingredient?.id ?? 'new'}`;

  return (
    <>
      <form class="flex flex-col gap-5" onSubmit={save}>
        <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field label="Nombre">
            <input
              class={inputClass}
              value={name}
              onInput={(e) => setName(e.currentTarget.value)}
              required
              maxLength={500}
              autofocus
            />
          </Field>
          <Field label="Categoría" hint="Por ejemplo verdura, condimento, cereal">
            <input
              class={inputClass}
              value={category}
              onInput={(e) => setCategory(e.currentTarget.value)}
              list={categoryListId}
              required
              maxLength={500}
            />
            <datalist id={categoryListId}>
              {categories.map((c) => (
                <option key={c} value={c} />
              ))}
            </datalist>
          </Field>
        </div>

        <UsdaPanel
          initialQuery={searchName ?? ''}
          selectedId={usda ? String(usda.fdc_id) : null}
          onPick={pickUsda}
        />

        <fieldset class="flex flex-col gap-3">
          <legend class={`${labelClass} mb-2`}>Nutrientes por 100 g</legend>
          {usda && (
            <p class="rounded border border-primary bg-primary/5 p-3 text-label-md text-on-surface">
              <Icon name="check_circle" class="text-primary" /> Valores de USDA:{' '}
              <strong>{usda.description}</strong> (id {usda.fdc_id}, {usda.data_type}).
              {missing.size > 0 &&
                ' Los que USDA no reporta están marcados «sin dato»: llénalos a mano.'}
            </p>
          )}
          {usda && estimate && (
            <p class="text-label-md text-outline">
              Estimación de la IA, solo como referencia (no se guarda):{' '}
              {nutrients
                .map(({ key, label, unit }) => `${label} ${estimate[key]} ${unit}`)
                .join(' · ')}
            </p>
          )}
          {hasEstimate && (
            <p class="rounded border border-amber-500 bg-amber-500/5 p-3 text-label-md text-on-surface">
              <Icon name="auto_awesome" class="text-amber-600" /> Valores{' '}
              <strong>estimados por IA</strong> a partir de conocimiento general, no de una fuente
              como USDA. Confírmalos o corrígelos.
            </p>
          )}
          {nutrientsLocked && (
            <p class="text-label-md text-outline">
              Vienen de {ingredient?.source === 'usda' ? 'USDA' : 'Open Food Facts'}
              {ingredient?.source_id ? ` (id ${ingredient.source_id})` : ''}; no se editan aquí.
            </p>
          )}
          <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {nutrients.map(({ key, label, unit }) => (
              <Field
                key={key}
                label={`${label} (${unit})`}
                hint={
                  missing.has(key) && values[key] === ''
                    ? 'sin dato en USDA: llénalo a mano'
                    : estimated.has(key)
                      ? 'estimado por IA'
                      : undefined
                }
              >
                <input
                  class={inputClass}
                  type="number"
                  min="0"
                  step="0.01"
                  inputMode="decimal"
                  value={values[key]}
                  onInput={(e) => {
                    setValues({ ...values, [key]: e.currentTarget.value });
                    setEstimated((current) => {
                      const next = new Set(current);
                      next.delete(key);
                      return next;
                    });
                  }}
                  required
                  disabled={nutrientsLocked || (usda !== null && !missing.has(key))}
                />
              </Field>
            ))}
          </div>
        </fieldset>

        {hasEstimate && (
          <label class="inline-flex items-start gap-2 text-body-sm text-on-surface">
            <input
              type="checkbox"
              class="mt-1 accent-primary"
              checked={reviewed}
              onChange={(e) => setReviewed(e.currentTarget.checked)}
              required
            />
            Revisé los nutrientes estimados por la IA y quiero guardarlos así.
          </label>
        )}

        <Field label="Densidad (g/ml)" hint="Opcional. Permite usar ml y l" class="sm:max-w-56">
          <input
            class={inputClass}
            type="number"
            min="0.001"
            step="0.001"
            inputMode="decimal"
            value={density}
            onInput={(e) => setDensity(e.currentTarget.value)}
          />
        </Field>

        <fieldset class="flex flex-col gap-2">
          <legend class={`${labelClass} mb-2`}>Conversiones de unidad</legend>
          <p class="text-label-md text-outline">
            Gramos que pesa una unidad: 1 diente = 3 g, 1 pieza = 120 g.
          </p>
          {conversions.map((row, index) => (
            <div key={row.key} class="flex items-center gap-2">
              <input
                class={`${inputClass} flex-1`}
                aria-label={`Unidad ${index + 1}`}
                placeholder="unidad (diente, pieza…)"
                value={row.unit}
                onInput={(e) =>
                  setConversions(replaced(conversions, index, { unit: e.currentTarget.value }))
                }
                required
              />
              <span class="text-outline">=</span>
              <input
                class={`${inputClass} w-32`}
                aria-label={`Gramos de una unidad ${index + 1}`}
                type="number"
                min="0.01"
                step="0.01"
                inputMode="decimal"
                placeholder="g"
                value={row.grams}
                onInput={(e) =>
                  setConversions(replaced(conversions, index, { grams: e.currentTarget.value }))
                }
                required
              />
              <span class="font-mono text-label-md text-outline">g</span>
              <button
                type="button"
                class={`${buttonClass('icon')} hover:text-error`}
                aria-label={`Quitar conversión ${index + 1}`}
                onClick={() => setConversions(removed(conversions, index))}
              >
                <Icon name="close" />
              </button>
            </div>
          ))}
          <button
            type="button"
            class={`${buttonClass('ghost')} self-start`}
            onClick={() => setConversions([...conversions, { key: rowKey(), unit: '', grams: '' }])}
          >
            <Icon name="add" />
            Agregar conversión
          </button>
        </fieldset>

        {error && (
          <p role="alert" class="whitespace-pre-line text-body-sm text-error">
            {error}
          </p>
        )}

        <div class="flex justify-end gap-3">
          {ingredient && onDeleted && (
            <button
              type="button"
              class={`${buttonClass('ghost')} mr-auto text-error hover:bg-error/10`}
              onClick={() => {
                setDeleteError(null);
                setConfirmingDelete(true);
              }}
              disabled={saving}
            >
              <Icon name="delete" />
              Borrar
            </button>
          )}
          <button type="button" class={buttonClass('ghost')} onClick={onClose} disabled={saving}>
            Cancelar
          </button>
          <button type="submit" class={buttonClass('primary')} disabled={saving}>
            {saving ? 'Guardando…' : ingredient ? 'Guardar ingrediente' : 'Crear ingrediente'}
          </button>
        </div>
      </form>
      {ingredient && onDeleted && (
        <ConfirmDialog
          open={confirmingDelete}
          title={`Borrar «${ingredient.name}»`}
          confirmLabel="Borrar ingrediente"
          danger
          busy={deleting}
          error={deleteError}
          onConfirm={remove}
          onCancel={() => setConfirmingDelete(false)}
        >
          Se borra del catálogo con sus conversiones de unidad. Solo es posible si ninguna receta lo
          usa. No se puede deshacer.
        </ConfirmDialog>
      )}
    </>
  );
}
