import { useCallback, useEffect, useState } from 'preact/hooks';
import { getPublishStatus, publishChanges } from '../../lib/admin-api';
import type { PendingChangeKind, PublishStatusRead } from '../../types/recipe';
import { buttonClass, Icon, messageOf } from './ui';

/** How often the status is asked for while a deploy is queued or running. */
const POLL_MS = 5_000;

const dateFormat = new Intl.DateTimeFormat('es-MX', { dateStyle: 'medium', timeStyle: 'short' });

const kindLabels: Record<PendingChangeKind, string> = {
  recipe_created: 'nueva',
  recipe_updated: 'editada',
  recipe_published: 'publicada',
  recipe_unpublished: 'despublicada',
  recipe_deleted: 'borrada',
  ingredient_updated: 'ingrediente editado',
};

function isRunning(status: PublishStatusRead | null): boolean {
  const run = status?.last_run?.status;
  return run === 'queued' || run === 'in_progress';
}

/**
 * The publish status, asked for when the page opens, after each `refresh()` and every few
 * seconds while a deploy is queued or running. The recipe list reads it for its badges.
 */
export function usePublishStatus() {
  const [status, setStatus] = useState<PublishStatusRead | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setStatus(await getPublishStatus());
      setError(null);
    } catch (cause) {
      setError(messageOf(cause));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const running = isRunning(status);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [running, refresh]);

  return { status, error, refresh };
}

interface PublishBarProps {
  status: PublishStatusRead | null;
  error: string | null;
  refresh: () => Promise<void>;
}

/** "N cambios sin publicar", the summary and the "Publicar cambios" button (D96). */
export function PublishBar({ status, error, refresh }: PublishBarProps) {
  const [launching, setLaunching] = useState(false);
  const [launchError, setLaunchError] = useState<string | null>(null);

  if (status === null) {
    return error ? (
      <p role="alert" class="rounded border border-error px-4 py-3 text-body-sm text-error">
        No se pudo leer el estado de la publicación: {error}
      </p>
    ) : null;
  }

  const count = status.pending_count;
  const running = isRunning(status);
  const run = status.last_run;
  const disabled = !status.enabled || count === 0 || running || launching;

  async function publish() {
    setLaunching(true);
    setLaunchError(null);
    try {
      await publishChanges();
    } catch (cause) {
      setLaunchError(messageOf(cause));
    } finally {
      await refresh();
      setLaunching(false);
    }
  }

  return (
    <section
      aria-label="Publicación del sitio"
      class="flex flex-col gap-3 rounded border border-outline-variant bg-surface-container-low px-4 py-3"
    >
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex flex-col gap-0.5">
          <p class="font-mono text-label-md uppercase tracking-wider text-on-surface">
            {count === 0
              ? 'Sin cambios por publicar'
              : `${count} ${count === 1 ? 'cambio sin publicar' : 'cambios sin publicar'}`}
          </p>
          {!status.enabled && (
            <p class="text-body-sm text-secondary">
              En local no se despliega: los cambios se registran, pero publicar solo funciona en
              producción.
            </p>
          )}
        </div>
        <button
          type="button"
          class={buttonClass('primary')}
          disabled={disabled}
          onClick={() => void publish()}
          title={
            !status.enabled
              ? 'En local no se despliega'
              : running
                ? 'Hay un deploy en curso'
                : count === 0
                  ? 'No hay cambios sin publicar'
                  : undefined
          }
        >
          <Icon name="publish" />
          {launching ? 'Lanzando…' : 'Publicar cambios'}
        </button>
      </div>

      {count > 0 && (
        <details>
          <summary class="cursor-pointer text-body-sm text-secondary">Ver los cambios</summary>
          <ul class="mt-2 flex flex-col gap-1 text-body-sm">
            {status.pending.map((item) => (
              <li key={item.recipe_id} class="flex flex-wrap items-baseline gap-x-2">
                <span class={item.deleted ? 'text-secondary line-through' : 'text-on-surface'}>
                  {item.title}
                </span>
                <span class="font-mono text-label-sm text-outline">
                  {item.kinds.map((kind) => kindLabels[kind]).join(' · ')}
                  {item.ingredient_names.length > 0 && ` (${item.ingredient_names.join(', ')})`}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}

      {run && <RunState run={run} />}
      {launchError && (
        <p role="alert" class="text-body-sm text-error">
          {launchError} Los cambios siguen pendientes.
        </p>
      )}
      {status.github_error && (
        <p role="alert" class="text-body-sm text-error">
          No se pudo consultar el deploy: {status.github_error}
        </p>
      )}
    </section>
  );
}

function RunState({ run }: { run: NonNullable<PublishStatusRead['last_run']> }) {
  const link = run.html_url && (
    <a href={run.html_url} target="_blank" rel="noopener noreferrer" class="underline">
      Ver el run en GitHub
    </a>
  );
  if (run.status === 'queued' || run.status === 'in_progress') {
    return (
      <p role="status" class="flex flex-wrap items-center gap-2 text-body-sm text-on-surface">
        <Icon name="progress_activity" class="animate-spin text-primary" />
        {run.status === 'queued' ? 'Deploy en espera…' : 'Deploy en curso…'} {link}
      </p>
    );
  }
  const when = run.finished_at ? dateFormat.format(new Date(run.finished_at)) : '';
  if (run.status === 'succeeded') {
    return (
      <p role="status" class="flex flex-wrap items-center gap-2 text-body-sm text-on-surface">
        <Icon name="check_circle" class="text-primary" />
        Sitio actualizado{when && ` el ${when}`}
      </p>
    );
  }
  return (
    <p role="alert" class="flex flex-wrap items-center gap-2 text-body-sm text-error">
      <Icon name="error" />
      {`El último deploy falló${run.conclusion ? ` (${run.conclusion})` : ''}` +
        (when ? ` el ${when}` : '') +
        ':'}{' '}
      los cambios siguen pendientes. {link}
    </p>
  );
}
