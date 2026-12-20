import { useEffect, useState } from 'preact/hooks';
import { listIngestAttempts } from '../../lib/admin-api';
import {
  attemptStatusLabels,
  detailHref,
  failureReason,
  formatCost,
  formatDuration,
  formatTokens,
} from '../../lib/ingest-attempts';
import type { IngestAttemptSummary } from '../../types/recipe';
import { messageOf } from './ui';

const dateFormat = new Intl.DateTimeFormat('es-MX', { dateStyle: 'medium', timeStyle: 'medium' });

/** Whether an attempt ended well, for the colour of its status. */
export function statusClass(status: string): string {
  return status === 'ok' ? 'text-primary' : 'text-error';
}

/** /admin/ingesta/intentos: the latest ingest attempts, newest first, each linking to its detail. */
export default function AttemptList() {
  const [attempts, setAttempts] = useState<IngestAttemptSummary[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    listIngestAttempts()
      .then(setAttempts)
      .catch((error: unknown) => setLoadError(messageOf(error)));
  }, []);

  if (loadError) {
    return (
      <p role="alert" class="text-error">
        No se pudieron cargar los intentos: {loadError}
      </p>
    );
  }
  if (attempts === null) {
    return (
      <p role="status" class="font-mono text-label-md text-secondary">
        Cargando intentos…
      </p>
    );
  }
  if (attempts.length === 0) {
    return (
      <p class="font-mono text-body-md text-secondary">
        Todavía no hay intentos. Se registran al procesar una receta en{' '}
        <a class="underline" href="/admin/ingesta">
          /admin/ingesta
        </a>
        .
      </p>
    );
  }

  return (
    <div class="overflow-x-auto rounded-lg border border-outline-variant">
      <table class="w-full border-collapse text-left font-mono text-body-sm">
        <thead class="bg-surface-container-low text-label-sm uppercase tracking-wider text-secondary">
          <tr>
            <th class="px-4 py-3">Intento</th>
            <th class="px-4 py-3">Fecha</th>
            <th class="px-4 py-3">Estado</th>
            <th class="px-4 py-3 text-right">Tokens (entrada / salida)</th>
            <th class="px-4 py-3 text-right">Costo aprox.</th>
            <th class="px-4 py-3 text-right">Duración</th>
          </tr>
        </thead>
        <tbody>
          {attempts.map((attempt) => (
            <tr key={attempt.attempt_id} class="border-t border-surface-container align-top">
              <td class="px-4 py-3">
                <a class="font-bold underline" href={detailHref(attempt.attempt_id)}>
                  {attempt.attempt_id}
                </a>
              </td>
              <td class="whitespace-nowrap px-4 py-3">
                {dateFormat.format(new Date(attempt.created_at))}
              </td>
              <td class={`px-4 py-3 ${statusClass(attempt.status)}`}>
                <span class="font-bold">
                  {attemptStatusLabels[attempt.status] ?? attempt.status}
                </span>
                {attempt.error_reason && (
                  <span class="block text-label-sm font-normal">
                    {failureReason(attempt.error_reason)}
                  </span>
                )}
              </td>
              <td class="whitespace-nowrap px-4 py-3 text-right">
                {formatTokens(attempt.input_tokens)} / {formatTokens(attempt.output_tokens)}
              </td>
              <td class="whitespace-nowrap px-4 py-3 text-right">
                {formatCost(attempt.estimated_cost_usd)}
              </td>
              <td class="whitespace-nowrap px-4 py-3 text-right">
                {formatDuration(attempt.duration_ms)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
