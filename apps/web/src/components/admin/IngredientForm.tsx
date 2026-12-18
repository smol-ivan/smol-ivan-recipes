import { useState } from 'preact/hooks';
import { createIngredient, updateIngredient } from '../../lib/admin-api';
import type { Ingredient, IngredientCreate } from '../../types/recipe';
import { Modal } from './Modal';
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
  /** Categories already in use, offered as suggestions. */
  categories: string[];
  onSaved: (ingredient: Ingredient) => void;
  onClose: () => void;
}

/**
 * Create an ingredient (source "manual") or edit one: name, category, the 7 nutrients per 100 g,
 * an optional density and its unit conversions. Nutrients that came from USDA or Open Food Facts
 * are read-only, so they never stop matching their source.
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
  categories,
  onSaved,
  onClose,
}: IngredientFormProps) {
  const [name, setName] = useState(ingredient?.name ?? initialName);
  const [category, setCategory] = useState(ingredient?.category ?? '');
  const [values, setValues] = useState<Record<NutrientKey, string>>(() => {
    const entries = nutrients.map(({ key }) => [key, ingredient ? String(ingredient[key]) : '']);
    return Object.fromEntries(entries) as Record<NutrientKey, string>;
  });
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

  const nutrientsLocked = ingredient !== null && ingredient.source !== 'manual';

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
            density_g_per_ml: numberOrNull(density),
            unit_conversions: unitConversions,
          })
        : await createIngredient({
            name: name.trim(),
            category: category.trim(),
            ...nutrientValues,
            density_g_per_ml: numberOrNull(density),
            source: 'manual',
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

  const categoryListId = `categories-${ingredient?.id ?? 'new'}`;

  return (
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

      <fieldset class="flex flex-col gap-3">
        <legend class={`${labelClass} mb-2`}>Nutrientes por 100 g</legend>
        {nutrientsLocked && (
          <p class="text-label-md text-outline">
            Vienen de {ingredient?.source === 'usda' ? 'USDA' : 'Open Food Facts'}
            {ingredient?.source_id ? ` (id ${ingredient.source_id})` : ''}; no se editan aquí.
          </p>
        )}
        <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {nutrients.map(({ key, label, unit }) => (
            <Field key={key} label={`${label} (${unit})`}>
              <input
                class={inputClass}
                type="number"
                min="0"
                step="0.01"
                inputMode="decimal"
                value={values[key]}
                onInput={(e) => setValues({ ...values, [key]: e.currentTarget.value })}
                required
                disabled={nutrientsLocked}
              />
            </Field>
          ))}
        </div>
      </fieldset>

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
        <button type="button" class={buttonClass('ghost')} onClick={onClose} disabled={saving}>
          Cancelar
        </button>
        <button type="submit" class={buttonClass('primary')} disabled={saving}>
          {saving ? 'Guardando…' : ingredient ? 'Guardar ingrediente' : 'Crear ingrediente'}
        </button>
      </div>
    </form>
  );
}
