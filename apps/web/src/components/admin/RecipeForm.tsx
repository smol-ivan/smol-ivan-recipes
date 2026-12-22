import { useEffect, useMemo, useRef, useState } from 'preact/hooks';
import {
  AdminApiError,
  createRecipe,
  getRecipe,
  listAllIngredients,
  previewNutrition,
  searchIngredients,
  suggestFreeSlug,
  updateRecipe,
} from '../../lib/admin-api';
import { dropProposal, takeProposal } from '../../lib/ingest-proposal';
import { categoryLabels, noteTypeLabels, roleLabels, statusLabels } from '../../lib/labels';
import { recipeCode } from '../../lib/recipe-code';
import type {
  EstimatedNutrition,
  Ingredient,
  IngestProposal,
  RecipeCategory,
  RecipeDetail,
  RecipeNoteType,
  RecipeNutrition,
  RecipeRole,
  RecipeStatus,
} from '../../types/recipe';
import { IngredientForm } from './IngredientForm';
import { IngredientRows, type RowProblem } from './IngredientRows';
import { NutritionPanel, type PreviewState } from './NutritionPanel';
import {
  emptyForm,
  emptyNote,
  emptyStep,
  formFromProposal,
  formFromRecipe,
  ingredientLines,
  MASS_AND_VOLUME_UNITS,
  recipeBody,
  SLUG_PATTERN,
  slugify,
  withAmountChange,
  type FormState,
  type MetaState,
} from './recipe-form-model';
import { StatusBadge } from './RecipeList';
import {
  buttonClass,
  Field,
  Icon,
  inputClass,
  labelClass,
  messageOf,
  moved,
  removed,
  replaced,
  RowControls,
  textareaClass,
} from './ui';

const PREVIEW_DELAY_MS = 400;

type Phase =
  | { kind: 'loading' }
  | { kind: 'ready' }
  | { kind: 'missing'; slug: string }
  | { kind: 'error'; message: string };

interface IngredientDialog {
  ingredient: Ingredient | null;
  name?: string;
  unit?: string;
  /** The row that gets the ingredient once it is created. */
  rowKey?: string;
  /** Nutrients the AI suggested for the new ingredient. */
  estimate?: EstimatedNutrition | null;
  /** The AI's English name for the ingredient, to prefill the USDA search. */
  searchName?: string | null;
}

/**
 * Create a recipe (/admin/editar) or edit one (/admin/editar?slug=...). Nutrition comes from the
 * API's preview while editing and from the saved recipe after saving.
 */
export default function RecipeForm() {
  const [phase, setPhase] = useState<Phase>({ kind: 'loading' });
  const [saved, setSaved] = useState<RecipeDetail | null>(null);
  const [form, setForm] = useState<FormState>(emptyForm);
  const [slugTouched, setSlugTouched] = useState(false);
  /** The AI proposal being reviewed; null for a recipe that is typed or already saved. */
  const [proposal, setProposal] = useState<IngestProposal | null>(null);
  const [slugSuggestion, setSlugSuggestion] = useState<string | null>(null);

  const [catalog, setCatalog] = useState<Map<number, Ingredient>>(new Map());
  const [catalogVersion, setCatalogVersion] = useState(0);
  const [ingredientDialog, setIngredientDialog] = useState<IngredientDialog | null>(null);

  const [preview, setPreview] = useState<PreviewState>({ kind: 'idle' });
  const [lastNutrition, setLastNutrition] = useState<RecipeNutrition | null>(null);
  const [computedGrams, setComputedGrams] = useState<Record<string, number>>({});
  const [unitProblems, setUnitProblems] = useState<Record<string, RowProblem>>({});
  const previewRequest = useRef(0);

  const [showRowChecks, setShowRowChecks] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveErrors, setSaveErrors] = useState<string[]>([]);
  const [slugError, setSlugError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  function loadRecipe(recipe: RecipeDetail) {
    setSaved(recipe);
    setForm(formFromRecipe(recipe));
    setSlugTouched(true);
    setLastNutrition(recipe.nutrition);
    setShowRowChecks(false);
    document.title = `${recipe.title} · Admin · Recetario`;
  }

  useEffect(() => {
    listAllIngredients()
      .then((list) => setCatalog(new Map(list.map((i) => [i.id, i]))))
      // The catalogue only feeds suggestions; the search still works without it.
      .catch(() => undefined);

    const query = new URLSearchParams(window.location.search);
    const slug = query.get('slug');
    if (!slug) {
      // /admin/editar?ingesta=1 opens the proposal of /admin/ingesta, which is not saved yet.
      const stashed = query.has('ingesta') ? takeProposal() : null;
      if (stashed) {
        setProposal(stashed);
        setForm(formFromProposal(stashed));
        setSlugTouched(true);
        setShowRowChecks(true);
        document.title = `${stashed.title} · Propuesta · Admin · Recetario`;
      }
      setPhase({ kind: 'ready' });
      return;
    }
    getRecipe(slug)
      .then((recipe) => {
        loadRecipe(recipe);
        setPhase({ kind: 'ready' });
      })
      .catch((error: unknown) =>
        setPhase(
          error instanceof AdminApiError && error.status === 404
            ? { kind: 'missing', slug }
            : { kind: 'error', message: messageOf(error) },
        ),
      );
  }, []);

  // --- Nutrition preview -------------------------------------------------------------------

  const { lines, lineKeys, rowChecks } = useMemo(() => {
    const result = ingredientLines(form.ingredients);
    return {
      lines: result.lines,
      lineKeys: result.rowOfLine.map((index) => form.ingredients[index].key),
      rowChecks: result.problems,
    };
  }, [form.ingredients]);

  const servings = Number(form.meta.servings);
  const validServings = Number.isInteger(servings) && servings > 0 && servings <= 1000;

  // Only what the nutrition depends on, so editing a note or a group does not ask again.
  const previewBody = useMemo(
    () =>
      JSON.stringify({
        servings,
        ingredients: lines.map((line) => ({
          ingredient_id: line.ingredient_id,
          quantity_g: line.quantity_g,
          display_quantity: line.display_quantity,
          display_unit: line.display_unit,
          optional: line.optional,
          discarded: line.discarded,
        })),
      }),
    [servings, lines],
  );

  useEffect(() => {
    if (phase.kind !== 'ready') return;
    const request = ++previewRequest.current;
    if (!validServings) {
      setPreview({ kind: 'error', message: 'Escribe las porciones para ver la nutrición.' });
      return;
    }
    setPreview({ kind: 'loading' });
    const keys = lineKeys;
    const timer = setTimeout(() => {
      previewNutrition(JSON.parse(previewBody))
        .then((result) => {
          if (request !== previewRequest.current) return;
          setPreview({ kind: 'ready', nutrition: result.nutrition });
          setLastNutrition(result.nutrition);
          setComputedGrams(Object.fromEntries(result.quantities_g.map((g, i) => [keys[i], g])));
          setUnitProblems({});
        })
        .catch((error: unknown) => {
          if (request !== previewRequest.current) return;
          const problems = unitProblemsByRow(error, keys);
          setUnitProblems(problems);
          setPreview({
            kind: 'error',
            message:
              Object.keys(problems).length > 0
                ? 'Corrige la unidad marcada para ver la nutrición.'
                : messageOf(error),
          });
        });
    }, PREVIEW_DELAY_MS);
    return () => clearTimeout(timer);
    // lineKeys changes together with previewBody; catalogVersion asks again after an
    // ingredient gains a conversion.
  }, [previewBody, validServings, catalogVersion, phase.kind]);

  // --- Editing -----------------------------------------------------------------------------

  function setMeta(changes: Partial<MetaState>) {
    setForm((current) => ({ ...current, meta: { ...current.meta, ...changes } }));
  }

  function setTitle(title: string) {
    setMeta(slugTouched ? { title } : { title, slug: slugify(title) });
  }

  async function openIngredientEditor(ingredientId: number, unit?: string) {
    let ingredient = catalog.get(ingredientId);
    if (!ingredient) {
      const name = form.ingredients.find((r) => r.ingredientId === ingredientId)?.ingredientName;
      const found = await searchIngredients(name ?? '', 50).catch(() => []);
      ingredient = found.find((i) => i.id === ingredientId);
    }
    if (ingredient) setIngredientDialog({ ingredient, unit });
  }

  function ingredientSaved(ingredient: Ingredient) {
    const dialog = ingredientDialog;
    setCatalog((current) => new Map(current).set(ingredient.id, ingredient));
    setCatalogVersion((v) => v + 1);
    setForm((current) => ({
      ...current,
      ingredients: current.ingredients.map((row) => {
        if (dialog?.rowKey === row.key) {
          return withAmountChange(row, {
            ingredientId: ingredient.id,
            ingredientName: ingredient.name,
          });
        }
        return row.ingredientId === ingredient.id
          ? { ...row, ingredientName: ingredient.name }
          : row;
      }),
    }));
    setIngredientDialog(null);
  }

  function ingredientDeleted(ingredient: Ingredient) {
    setCatalog((current) => {
      const next = new Map(current);
      next.delete(ingredient.id);
      return next;
    });
    setCatalogVersion((v) => v + 1);
    // A line that used it keeps the name as text and asks for an ingredient again.
    setForm((current) => ({
      ...current,
      ingredients: current.ingredients.map((row) =>
        row.ingredientId === ingredient.id ? { ...row, ingredientId: null, grams: '' } : row,
      ),
    }));
    setIngredientDialog(null);
  }

  const categories = useMemo(
    () => [...new Set([...catalog.values()].map((i) => i.category))].sort(),
    [catalog],
  );

  // --- Saving ------------------------------------------------------------------------------

  async function save(event: Event) {
    event.preventDefault();
    setNotice(null);
    setSaveErrors([]);
    setSlugError(null);
    setSlugSuggestion(null);
    if (Object.keys(rowChecks).length > 0) {
      setShowRowChecks(true);
      setSaveErrors(['Revisa los ingredientes marcados.']);
      return;
    }
    const body = recipeBody(form, lines);
    const keys = lineKeys;
    setSaving(true);
    try {
      const wasPublished = saved?.status === 'published';
      const result = saved ? await updateRecipe(saved.slug, body) : await createRecipe(body);
      const created = saved === null;
      loadRecipe(result);
      setProposal(null);
      dropProposal();
      window.history.replaceState(
        null,
        '',
        `/admin/editar?slug=${encodeURIComponent(result.slug)}`,
      );
      // Saving a published recipe (or unpublishing one) leaves a pending change (D96).
      setNotice(
        result.status === 'published' || wasPublished
          ? 'Guardado. Se verá en la página pública cuando publiques los cambios.'
          : `${created ? 'Receta creada' : 'Cambios guardados'}. Es un borrador: la página ` +
              'pública no lo muestra.',
      );
    } catch (error) {
      if (error instanceof AdminApiError && error.status === 409) {
        setSlugError('Ya existe una receta con ese slug.');
        setSaveErrors(['Ya existe una receta con ese slug.']);
        suggestFreeSlug(body.slug)
          .then(setSlugSuggestion)
          .catch(() => undefined);
      } else {
        const problems = unitProblemsByRow(error, keys);
        setUnitProblems(problems);
        setSaveErrors(messageOf(error).split('\n'));
      }
    } finally {
      setSaving(false);
    }
  }

  // --- Rendering ---------------------------------------------------------------------------

  if (phase.kind === 'loading') {
    return <p class="font-mono text-body-sm text-outline">Cargando…</p>;
  }
  if (phase.kind === 'missing' || phase.kind === 'error') {
    return (
      <div class="flex flex-col items-start gap-4">
        <p role="alert" class="text-body-md text-error">
          {phase.kind === 'missing'
            ? `No existe ninguna receta con el slug «${phase.slug}».`
            : phase.message}
        </p>
        <a href="/admin" class={buttonClass('ghost')}>
          Volver a la lista
        </a>
      </div>
    );
  }

  const { meta } = form;
  const problems: Record<string, RowProblem> = { ...unitProblems };
  if (showRowChecks) {
    for (const [key, message] of Object.entries(rowChecks)) problems[key] ??= { message };
  }

  return (
    <form class="flex flex-col gap-8 pb-28" onSubmit={save}>
      <header class="flex flex-wrap items-end justify-between gap-4 border-b border-surface-container pb-6">
        <div class="flex flex-col gap-1">
          <a
            href="/admin"
            class="font-mono text-label-sm uppercase tracking-widest text-secondary hover:text-primary"
          >
            ← Recetas
          </a>
          <h1 class="font-mono text-headline-lg text-on-surface">
            {saved ? meta.title || saved.title : 'Nueva receta'}
          </h1>
          {saved && (
            <div class="flex items-center gap-3 font-mono text-label-md text-outline">
              <span>{recipeCode(saved.id)}</span>
              <StatusBadge status={saved.status} />
              {saved.status === 'published' && (
                <a
                  href={`/recetas/${saved.slug}`}
                  class="hover:text-primary"
                  title="Muestra el último build"
                >
                  Página pública ↗
                </a>
              )}
            </div>
          )}
        </div>
      </header>

      {proposal && <ProposalBanner proposal={proposal} />}

      <div class="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div class="flex flex-col gap-10">
          {/* --- General ------------------------------------------------------------------- */}
          <section class="flex flex-col gap-4" aria-labelledby="general-heading">
            <h2 id="general-heading" class={labelClass}>
              General
            </h2>
            <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Título">
                <input
                  class={inputClass}
                  value={meta.title}
                  onInput={(e) => setTitle(e.currentTarget.value)}
                  required
                  maxLength={500}
                />
              </Field>
              <Field
                label="Slug"
                hint="Minúsculas, números y guiones. Es la URL pública."
                error={slugError}
              >
                <input
                  class={`${inputClass} font-mono`}
                  value={meta.slug}
                  onInput={(e) => {
                    setSlugTouched(true);
                    setSlugError(null);
                    setSlugSuggestion(null);
                    setMeta({ slug: e.currentTarget.value });
                  }}
                  required
                  pattern={SLUG_PATTERN}
                  maxLength={200}
                  aria-invalid={slugError !== null || undefined}
                />
                {slugError && slugSuggestion && (
                  <button
                    type="button"
                    class="self-start font-mono text-label-sm uppercase tracking-wider text-primary hover:underline"
                    onClick={(event) => {
                      // The button sits inside the label: do not let the click reach the input.
                      event.preventDefault();
                      setMeta({ slug: slugSuggestion });
                      setSlugError(null);
                      setSlugSuggestion(null);
                    }}
                  >
                    Usar «{slugSuggestion}»
                  </button>
                )}
              </Field>
            </div>
            <Field label="Descripción">
              <textarea
                class={textareaClass}
                value={meta.description}
                onInput={(e) => setMeta({ description: e.currentTarget.value })}
                maxLength={10_000}
                rows={3}
              />
            </Field>
            <div class="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <Field label="Categoría">
                <select
                  class={inputClass}
                  value={meta.category}
                  onChange={(e) => setMeta({ category: e.currentTarget.value as RecipeCategory })}
                >
                  {Object.entries(categoryLabels).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Rol" hint="Para combinar platillos en el meal prep">
                <select
                  class={inputClass}
                  value={meta.role}
                  onChange={(e) => setMeta({ role: e.currentTarget.value as RecipeRole | '' })}
                >
                  <option value="">—</option>
                  {Object.entries(roleLabels).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Status">
                <select
                  class={inputClass}
                  value={meta.status}
                  onChange={(e) => setMeta({ status: e.currentTarget.value as RecipeStatus })}
                >
                  {Object.entries(statusLabels).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <div class="grid grid-cols-2 gap-4 sm:grid-cols-5">
              <NumberField
                label="Porciones"
                value={meta.servings}
                onInput={(servings) => setMeta({ servings })}
                min={1}
                max={1000}
                required
              />
              <NumberField
                label="Prep. (min)"
                value={meta.prepMin}
                onInput={(prepMin) => setMeta({ prepMin })}
                min={0}
                max={10_000}
                required
              />
              <NumberField
                label="Cocción (min)"
                value={meta.cookMin}
                onInput={(cookMin) => setMeta({ cookMin })}
                min={0}
                max={10_000}
                required
              />
              <NumberField
                label="Días en refri"
                value={meta.fridgeDays}
                onInput={(fridgeDays) => setMeta({ fridgeDays })}
                min={0}
                max={3650}
              />
              <NumberField
                label="Días congelador"
                value={meta.freezerDays}
                onInput={(freezerDays) => setMeta({ freezerDays })}
                min={0}
                max={3650}
              />
            </div>
            <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="URL de origen" hint="Opcional: de dónde salió la receta">
                <input
                  class={inputClass}
                  type="url"
                  value={meta.sourceUrl}
                  onInput={(e) => setMeta({ sourceUrl: e.currentTarget.value })}
                  maxLength={500}
                />
              </Field>
              <Field label="URL de imagen" hint="Opcional">
                <input
                  class={inputClass}
                  type="url"
                  value={meta.imageUrl}
                  onInput={(e) => setMeta({ imageUrl: e.currentTarget.value })}
                  maxLength={500}
                />
              </Field>
            </div>
            <Field label="Etiquetas" hint="Separadas por comas: Pescado, Cena rápida">
              <input
                class={inputClass}
                value={meta.tags}
                onInput={(e) => setMeta({ tags: e.currentTarget.value })}
              />
            </Field>
          </section>

          {/* --- Ingredients --------------------------------------------------------------- */}
          <section class="flex flex-col gap-4" aria-labelledby="ingredients-heading">
            <h2 id="ingredients-heading" class={labelClass}>
              Ingredientes
            </h2>
            <IngredientRows
              rows={form.ingredients}
              onChange={(ingredients) => setForm((current) => ({ ...current, ingredients }))}
              catalog={catalog}
              computedGrams={computedGrams}
              problems={problems}
              onCreateIngredient={(rowKey, name) => {
                const row = form.ingredients.find((r) => r.key === rowKey);
                const unit = row?.unit.trim();
                setIngredientDialog({
                  ingredient: null,
                  name,
                  rowKey,
                  estimate: row?.ingest?.estimate ?? null,
                  searchName: row?.ingest?.searchName ?? null,
                  // A unit like "diente" needs a conversion; g, kg, ml and l do not.
                  unit:
                    unit && !MASS_AND_VOLUME_UNITS.includes(unit.toLowerCase()) ? unit : undefined,
                });
              }}
              onEditIngredient={openIngredientEditor}
            />
          </section>

          {/* --- Steps --------------------------------------------------------------------- */}
          <section class="flex flex-col gap-4" aria-labelledby="steps-heading">
            <h2 id="steps-heading" class={labelClass}>
              Pasos
            </h2>
            {form.steps.map((step, index) => (
              <div
                key={step.key}
                class="flex flex-col gap-2 rounded border border-outline-variant p-3"
              >
                <div class="flex flex-wrap items-center gap-2">
                  <span class="w-5 font-mono text-label-md text-outline">{index + 1}</span>
                  <input
                    class={`${inputClass} w-44`}
                    aria-label={`Etapa del paso ${index + 1}`}
                    placeholder="etapa (SELLADO)"
                    value={step.stage}
                    onInput={(e) =>
                      setForm({
                        ...form,
                        steps: replaced(form.steps, index, { stage: e.currentTarget.value }),
                      })
                    }
                  />
                  <input
                    class={`${inputClass} min-w-40 flex-1`}
                    aria-label={`Condición del paso ${index + 1}`}
                    placeholder="condición (Fuego medio · 5 min)"
                    value={step.condition}
                    onInput={(e) =>
                      setForm({
                        ...form,
                        steps: replaced(form.steps, index, { condition: e.currentTarget.value }),
                      })
                    }
                  />
                  <RowControls
                    index={index}
                    count={form.steps.length}
                    what="paso"
                    onMove={(delta) => setForm({ ...form, steps: moved(form.steps, index, delta) })}
                    onRemove={() => setForm({ ...form, steps: removed(form.steps, index) })}
                  />
                </div>
                <textarea
                  class={`${textareaClass} ml-7`}
                  aria-label={`Instrucción del paso ${index + 1}`}
                  placeholder="Instrucción"
                  rows={2}
                  maxLength={10_000}
                  value={step.instruction}
                  onInput={(e) =>
                    setForm({
                      ...form,
                      steps: replaced(form.steps, index, { instruction: e.currentTarget.value }),
                    })
                  }
                />
              </div>
            ))}
            <button
              type="button"
              class={`${buttonClass('ghost')} self-start`}
              onClick={() => setForm({ ...form, steps: [...form.steps, emptyStep()] })}
            >
              <Icon name="add" />
              Agregar paso
            </button>
          </section>

          {/* --- Notes --------------------------------------------------------------------- */}
          <section class="flex flex-col gap-4" aria-labelledby="notes-heading">
            <h2 id="notes-heading" class={labelClass}>
              Notas
            </h2>
            {form.notes.length === 0 && (
              <p class="text-body-sm text-outline">
                Sustituciones, técnica o equipo. Aparecen en la página de la receta.
              </p>
            )}
            {form.notes.map((note, index) => (
              <div
                key={note.key}
                class="flex flex-col gap-2 rounded border border-outline-variant p-3"
              >
                <div class="flex flex-wrap items-center gap-2">
                  <select
                    class={`${inputClass} w-40`}
                    aria-label={`Tipo de la nota ${index + 1}`}
                    value={note.type}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        notes: replaced(form.notes, index, {
                          type: e.currentTarget.value as RecipeNoteType,
                        }),
                      })
                    }
                  >
                    {Object.entries(noteTypeLabels).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                  <input
                    class={`${inputClass} min-w-40 flex-1`}
                    aria-label={`Tema de la nota ${index + 1}`}
                    placeholder="tema (Mirin)"
                    value={note.relatedTo}
                    onInput={(e) =>
                      setForm({
                        ...form,
                        notes: replaced(form.notes, index, { relatedTo: e.currentTarget.value }),
                      })
                    }
                  />
                  <RowControls
                    index={index}
                    count={form.notes.length}
                    what="nota"
                    onMove={(delta) => setForm({ ...form, notes: moved(form.notes, index, delta) })}
                    onRemove={() => setForm({ ...form, notes: removed(form.notes, index) })}
                  />
                </div>
                <textarea
                  class={textareaClass}
                  aria-label={`Texto de la nota ${index + 1}`}
                  placeholder="Texto"
                  rows={2}
                  maxLength={10_000}
                  value={note.content}
                  onInput={(e) =>
                    setForm({
                      ...form,
                      notes: replaced(form.notes, index, { content: e.currentTarget.value }),
                    })
                  }
                />
              </div>
            ))}
            <button
              type="button"
              class={`${buttonClass('ghost')} self-start`}
              onClick={() => setForm({ ...form, notes: [...form.notes, emptyNote()] })}
            >
              <Icon name="add" />
              Agregar nota
            </button>
          </section>
        </div>

        <aside class="lg:sticky lg:top-6 lg:self-start">
          <NutritionPanel
            state={preview}
            last={lastNutrition}
            servings={meta.servings}
            warnings={Object.keys(rowChecks).length}
          />
        </aside>
      </div>

      {/* --- Save bar ---------------------------------------------------------------------- */}
      <div class="fixed inset-x-0 bottom-0 z-20 border-t border-outline-variant bg-surface-container-lowest/95 backdrop-blur">
        <div class="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-4 px-6 py-3 md:px-12">
          <div class="min-w-0 flex-1 text-body-sm" aria-live="polite">
            {notice && (
              <p role="status" class="text-on-surface">
                <Icon name="check_circle" class="text-primary" /> {notice}
              </p>
            )}
            {saveErrors.length > 0 && (
              <ul role="alert" class="text-error">
                {saveErrors.map((message) => (
                  <li key={message}>{message}</li>
                ))}
              </ul>
            )}
          </div>
          <div class="flex items-center gap-3">
            <a href="/admin" class={buttonClass('ghost')}>
              Volver
            </a>
            <button type="submit" class={buttonClass('primary')} disabled={saving}>
              {saving ? 'Guardando…' : saved ? 'Guardar cambios' : 'Crear receta'}
            </button>
          </div>
        </div>
      </div>

      <IngredientForm
        open={ingredientDialog !== null}
        ingredient={ingredientDialog?.ingredient ?? null}
        initialName={ingredientDialog?.name}
        initialUnit={ingredientDialog?.unit}
        estimate={ingredientDialog?.estimate}
        searchName={ingredientDialog?.searchName}
        categories={categories}
        onSaved={ingredientSaved}
        onDeleted={ingredientDeleted}
        onClose={() => setIngredientDialog(null)}
      />
    </form>
  );
}

function NumberField({
  label,
  value,
  onInput,
  min,
  max,
  required = false,
}: {
  label: string;
  value: string;
  onInput: (value: string) => void;
  min: number;
  max: number;
  required?: boolean;
}) {
  return (
    <Field label={label}>
      <input
        class={inputClass}
        type="number"
        inputMode="numeric"
        step="1"
        min={min}
        max={max}
        value={value}
        onInput={(e) => onInput(e.currentTarget.value)}
        required={required}
      />
    </Field>
  );
}

/** Unit problems of a failed request, keyed by the row of each line. */
function unitProblemsByRow(error: unknown, lineKeys: string[]): Record<string, RowProblem> {
  if (!(error instanceof AdminApiError)) return {};
  const problems: Record<string, RowProblem> = {};
  for (const problem of error.unitProblems) {
    const key = lineKeys[problem.index];
    if (key === undefined) continue;
    problems[key] = {
      message: `«${problem.ingredientName}» no tiene conversión de «${problem.unit}» a gramos.`,
      unit: problem.unit,
      ingredientId: problem.ingredientId,
    };
  }
  return problems;
}

/** What the AI proposed, what is still unsaved and what to check. */
function ProposalBanner({ proposal }: { proposal: IngestProposal }) {
  const { input_tokens: input, output_tokens: output } = proposal.usage;
  const warnings = proposalWarnings(proposal);
  return (
    <aside
      class="flex flex-col gap-2 rounded border border-amber-500 bg-amber-500/5 p-4"
      aria-label="Propuesta de la IA"
    >
      <p class="font-mono text-label-md font-bold uppercase tracking-wider text-on-surface">
        <Icon name="auto_awesome" class="text-amber-600" /> Propuesta de la IA — sin guardar
      </p>
      <p class="text-body-sm text-on-surface-variant">
        Revisa todo antes de guardar: la IA puede equivocarse. Se guardará como borrador. Las líneas
        resaltadas necesitan un ingrediente del catálogo o una conversión a gramos.
      </p>
      {warnings.length > 0 && (
        <ul class="list-disc pl-5 text-body-sm text-on-surface">
          {warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}
      <p class="font-mono text-label-sm text-outline">
        {input} tokens de entrada · {output} de salida · modelo {proposal.usage.model_id}
      </p>
    </aside>
  );
}

/** The proposal's warnings in Spanish, worked out from its lines (the API's are in English). */
function proposalWarnings(proposal: IngestProposal): string[] {
  const count = (test: (line: IngestProposal['ingredients'][number]) => boolean) =>
    proposal.ingredients.filter(test).length;
  const warnings: string[] = [];
  if (proposal.ingredients.length === 0) warnings.push('No se encontraron ingredientes.');
  const unmatched = count((line) => line.status === 'unmatched');
  if (unmatched > 0) warnings.push(`${unmatched} ingrediente(s) no están en el catálogo.`);
  const missing = count((line) => line.status === 'unit_missing');
  if (missing > 0) warnings.push(`${missing} ingrediente(s) no tienen conversión a gramos.`);
  const noAmount = count((line) => line.quantity == null);
  if (noAmount > 0) {
    warnings.push(
      `${noAmount} ingrediente(s) sin cantidad (al gusto): entran como opcionales con 1 g simbólico.`,
    );
  }
  if (proposal.warnings.some((warning) => warning.includes('is taken'))) {
    warnings.push('El slug que correspondía ya existe: se sugirió otro.');
  }
  return warnings;
}
