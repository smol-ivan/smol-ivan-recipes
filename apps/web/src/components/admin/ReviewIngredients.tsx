import { useEffect, useState } from 'preact/hooks';
import { listAllIngredients, listIngredientsBySource } from '../../lib/admin-api';
import type { Ingredient } from '../../types/recipe';
import { IngredientForm } from './IngredientForm';
import { buttonClass, Icon, messageOf } from './ui';

/** Where the nutrients of an ingredient that still needs a look come from. */
const originLabels: Record<string, string> = {
  ai: 'Estimado por IA',
  manual: 'Escrito a mano',
};

// The ones with an AI estimate go first: they are the least reliable.
const rank = (ingredient: Ingredient) => (ingredient.source === 'ai' ? 0 : 1);

function sortForReview(ingredients: Ingredient[]): Ingredient[] {
  return [...ingredients].sort(
    (a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name, 'es', { sensitivity: 'base' }),
  );
}

/**
 * /admin/revisar: ingredients whose nutrients were estimated by the AI or typed by hand, to correct
 * them one by one with a USDA search. A corrected ingredient has source "usda" and leaves the list.
 */
export default function ReviewIngredients() {
  const [ingredients, setIngredients] = useState<Ingredient[] | null>(null);
  const [categories, setCategories] = useState<string[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [editing, setEditing] = useState<Ingredient | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([listIngredientsBySource(['ai', 'manual']), listAllIngredients()])
      .then(([toReview, all]) => {
        setIngredients(sortForReview(toReview));
        setCategories([...new Set(all.map((i) => i.category))].sort());
      })
      .catch((error: unknown) => setLoadError(messageOf(error)));
  }, []);

  function saved(ingredient: Ingredient) {
    const stillPending = ingredient.source === 'ai' || ingredient.source === 'manual';
    setIngredients((current) =>
      current
        ? sortForReview([
            ...current.filter((i) => i.id !== ingredient.id),
            ...(stillPending ? [ingredient] : []),
          ])
        : current,
    );
    setNotice(
      stillPending
        ? `Guardaste «${ingredient.name}», pero sigue sin fuente verificada.`
        : `«${ingredient.name}» ahora viene de USDA.`,
    );
    setEditing(null);
  }

  function deleted(ingredient: Ingredient) {
    setIngredients((current) => current?.filter((i) => i.id !== ingredient.id) ?? null);
    setNotice(`Borraste «${ingredient.name}».`);
    setEditing(null);
  }

  const aiCount = ingredients?.filter((i) => i.source === 'ai').length ?? 0;

  return (
    <section class="flex flex-col gap-6">
      <div>
        <h1 class="font-mono text-headline-lg text-on-surface">Ingredientes por revisar</h1>
        <p class="text-body-sm text-secondary">
          {ingredients
            ? `${ingredients.length} ${ingredients.length === 1 ? 'ingrediente' : 'ingredientes'} sin fuente verificada` +
              (aiCount > 0 ? ` (${aiCount} con estimación de la IA, primero)` : '')
            : 'Cargando…'}
          . Ábrelos y corrígelos con una búsqueda en USDA.
        </p>
      </div>

      {notice && (
        <p
          role="status"
          class="rounded border border-outline-variant bg-surface-container-low px-4 py-3 text-body-sm"
        >
          {notice}
        </p>
      )}
      {loadError && (
        <p role="alert" class="rounded border border-error px-4 py-3 text-body-sm text-error">
          {loadError}
        </p>
      )}
      {ingredients && ingredients.length === 0 && (
        <p class="font-mono text-body-sm text-outline">
          Nada por revisar: todos vienen de una fuente.
        </p>
      )}

      {ingredients && ingredients.length > 0 && (
        <div class="overflow-x-auto rounded border border-outline-variant">
          <table class="w-full text-left text-body-sm">
            <thead class="bg-surface-container-low">
              <tr class="font-mono text-label-sm uppercase tracking-widest text-secondary">
                <th class="px-4 py-3 font-normal">Ingrediente</th>
                <th class="px-4 py-3 font-normal">Origen</th>
                <th class="px-4 py-3 font-normal">Por 100 g</th>
                <th class="px-4 py-3 font-normal">
                  <span class="sr-only">Acciones</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {ingredients.map((ingredient) => (
                <tr key={ingredient.id} class="border-t border-surface-container">
                  <td class="px-4 py-3">
                    <span class="font-medium text-on-surface">{ingredient.name}</span>
                    <div class="font-mono text-label-sm text-outline">{ingredient.category}</div>
                  </td>
                  <td class="px-4 py-3">
                    <span
                      class={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-label-sm uppercase tracking-wider ${
                        ingredient.source === 'ai'
                          ? 'border-amber-500 text-amber-700'
                          : 'border-outline-variant text-secondary'
                      }`}
                    >
                      {ingredient.source === 'ai' && <Icon name="auto_awesome" />}
                      {originLabels[ingredient.source] ?? ingredient.source}
                    </span>
                  </td>
                  <td class="px-4 py-3 font-mono text-label-md text-secondary">
                    {ingredient.kcal} kcal · P {ingredient.protein_g} · C {ingredient.carbs_g} · G{' '}
                    {ingredient.fat_g}
                  </td>
                  <td class="px-4 py-3">
                    <div class="flex justify-end">
                      <button
                        type="button"
                        class={buttonClass('ghost')}
                        onClick={() => setEditing(ingredient)}
                        aria-label={`Corregir ${ingredient.name} con USDA`}
                      >
                        <Icon name="search" />
                        Corregir con USDA
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <IngredientForm
        open={editing !== null}
        ingredient={editing}
        categories={categories}
        onSaved={saved}
        onDeleted={deleted}
        onClose={() => setEditing(null)}
      />
    </section>
  );
}
