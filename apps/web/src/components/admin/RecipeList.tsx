import { useEffect, useState } from 'preact/hooks';
import { deleteRecipe, listAllRecipes } from '../../lib/admin-api';
import { categoryLabels, statusLabels } from '../../lib/labels';
import { recipeCode } from '../../lib/recipe-code';
import type { RecipeSummary } from '../../types/recipe';
import { ConfirmDialog } from './ConfirmDialog';
import { PublishBar, usePublishStatus } from './PublishBar';
import { buttonClass, Icon, messageOf } from './ui';

const dateFormat = new Intl.DateTimeFormat('es-MX', { dateStyle: 'medium', timeStyle: 'short' });

/** Every recipe, drafts included, with links to edit them and a button to delete them. */
export default function RecipeList() {
  const [recipes, setRecipes] = useState<RecipeSummary[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [toDelete, setToDelete] = useState<RecipeSummary | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const publish = usePublishStatus();
  const pendingIds = new Set(publish.status?.pending_recipe_ids ?? []);

  useEffect(() => {
    listAllRecipes()
      .then(setRecipes)
      .catch((error: unknown) => setLoadError(messageOf(error)));
  }, []);

  async function confirmDelete() {
    if (!toDelete) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteRecipe(toDelete.slug);
      setRecipes((current) => current?.filter((r) => r.id !== toDelete.id) ?? null);
      setNotice(
        `Borraste «${toDelete.title}». ` +
          (toDelete.status === 'published'
            ? 'Su página pública desaparece cuando publiques los cambios.'
            : ''),
      );
      setToDelete(null);
      void publish.refresh();
    } catch (error) {
      setDeleteError(messageOf(error));
    } finally {
      setDeleting(false);
    }
  }

  return (
    <section class="flex flex-col gap-6">
      <div class="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 class="font-mono text-headline-lg text-on-surface">Recetas</h1>
          <p class="text-body-sm text-secondary">
            {recipes
              ? `${recipes.length} ${recipes.length === 1 ? 'receta' : 'recetas'}, borradores incluidos`
              : 'Cargando…'}
          </p>
        </div>
        <a href="/admin/editar" class={buttonClass('primary')}>
          <Icon name="add" />
          Nueva receta
        </a>
      </div>

      <PublishBar status={publish.status} error={publish.error} refresh={publish.refresh} />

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

      {recipes && recipes.length === 0 && (
        <p class="font-mono text-body-sm text-outline">Todavía no hay recetas.</p>
      )}

      {recipes && recipes.length > 0 && (
        <div class="overflow-x-auto rounded border border-outline-variant">
          <table class="w-full text-left text-body-sm">
            <thead class="bg-surface-container-low">
              <tr class="font-mono text-label-sm uppercase tracking-widest text-secondary">
                <th class="px-4 py-3 font-normal">Código</th>
                <th class="px-4 py-3 font-normal">Título</th>
                <th class="px-4 py-3 font-normal">Categoría</th>
                <th class="px-4 py-3 font-normal">Status</th>
                <th class="px-4 py-3 font-normal">Actualizada</th>
                <th class="px-4 py-3 font-normal">
                  <span class="sr-only">Acciones</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {recipes.map((recipe) => (
                <tr key={recipe.id} class="border-t border-surface-container">
                  <td class="px-4 py-3 font-mono text-label-md text-outline">
                    {recipeCode(recipe.id)}
                  </td>
                  <td class="px-4 py-3">
                    <a
                      href={`/admin/editar?slug=${encodeURIComponent(recipe.slug)}`}
                      class="font-medium text-on-surface hover:text-primary"
                    >
                      {recipe.title}
                    </a>
                    <div class="font-mono text-label-sm text-outline">{recipe.slug}</div>
                  </td>
                  <td class="px-4 py-3 text-secondary">{categoryLabels[recipe.category]}</td>
                  <td class="px-4 py-3">
                    <div class="flex flex-wrap items-center gap-1.5">
                      <StatusBadge status={recipe.status} />
                      {pendingIds.has(recipe.id) && <PendingBadge />}
                    </div>
                  </td>
                  <td class="px-4 py-3 text-secondary">
                    {dateFormat.format(new Date(recipe.updated_at))}
                  </td>
                  <td class="px-4 py-3">
                    <div class="flex justify-end gap-1">
                      <a
                        href={`/admin/editar?slug=${encodeURIComponent(recipe.slug)}`}
                        class={buttonClass('icon')}
                        aria-label={`Editar ${recipe.title}`}
                        title="Editar"
                      >
                        <Icon name="edit" />
                      </a>
                      <button
                        type="button"
                        class={`${buttonClass('icon')} hover:text-error`}
                        aria-label={`Borrar ${recipe.title}`}
                        title="Borrar"
                        onClick={() => {
                          setDeleteError(null);
                          setToDelete(recipe);
                        }}
                      >
                        <Icon name="delete" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <ConfirmDialog
        open={toDelete !== null}
        title="¿Borrar la receta?"
        confirmLabel="Borrar"
        danger
        busy={deleting}
        error={deleteError}
        onConfirm={confirmDelete}
        onCancel={() => setToDelete(null)}
      >
        <p>
          Se borra <strong class="text-on-surface">«{toDelete?.title}»</strong> con sus
          ingredientes, pasos y notas. No se puede deshacer.
        </p>
      </ConfirmDialog>
    </section>
  );
}

export function StatusBadge({ status }: { status: RecipeSummary['status'] }) {
  const published = status === 'published';
  return (
    <span
      class={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 font-mono text-label-sm uppercase tracking-wider ${
        published ? 'bg-primary text-on-primary' : 'border border-outline-variant text-secondary'
      }`}
    >
      {statusLabels[status]}
    </span>
  );
}

/** The public site does not show this recipe's latest changes yet. */
export function PendingBadge() {
  return (
    <span
      class="inline-flex items-center rounded border border-dashed border-primary px-2 py-0.5 font-mono text-label-sm uppercase tracking-wider text-primary"
      title="Tiene cambios que la página pública todavía no muestra"
    >
      Sin publicar
    </span>
  );
}
