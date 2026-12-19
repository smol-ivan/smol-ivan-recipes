import { useEffect, useState } from 'preact/hooks';
import type { ComponentChildren } from 'preact';
import { AdminApiError, getIngestAttempt } from '../../lib/admin-api';
import {
  attemptStatusLabels,
  failureReason,
  formatCost,
  formatDuration,
  formatTokens,
  prettyRaw,
} from '../../lib/ingest-attempts';
import type { IngestAttemptDetail } from '../../types/recipe';
import { statusClass } from './AttemptList';
import { messageOf } from './ui';

const dateFormat = new Intl.DateTimeFormat('es-MX', { dateStyle: 'long', timeStyle: 'medium' });

interface ImageSummary {
  original_bytes: number;
  original_width: number;
  original_height: number;
  sent_bytes: number;
  sent_width: number;
  sent_height: number;
}

function kb(bytes: number): string {
  return `${(bytes / 1024).toLocaleString('es-MX', { maximumFractionDigits: 0 })} KB`;
}

function Row({ label, children }: { label: string; children: ComponentChildren }) {
  return (
    <div class="flex flex-col gap-0.5 border-b border-surface-container py-3 sm:flex-row sm:gap-6">
      <dt class="w-56 shrink-0 font-mono text-label-sm uppercase tracking-wider text-secondary">
        {label}
      </dt>
      <dd class="min-w-0 break-words font-mono text-body-sm text-on-surface">{children}</dd>
    </div>
  );
}

/** /admin/ingesta/intentos/detalle?id=ing_xxxxxx: every field of one attempt. Read in the browser. */
export default function AttemptDetail() {
  const [attempt, setAttempt] = useState<IngestAttemptDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get('id');
    if (!id) {
      setLoadError('Falta el código del intento en la dirección (?id=ing_…).');
      return;
    }
    getIngestAttempt(id)
      .then(setAttempt)
      .catch((error: unknown) =>
        setLoadError(
          error instanceof AdminApiError && error.status === 404
            ? `No existe el intento ${id}. Puede haberse borrado con la limpieza de intentos viejos.`
            : messageOf(error),
        ),
      );
  }, []);

  if (loadError) {
    return (
      <p role="alert" class="text-error">
        {loadError}
      </p>
    );
  }
  if (attempt === null) {
    return (
      <p role="status" class="font-mono text-label-md text-secondary">
        Cargando intento…
      </p>
    );
  }

  const summary = attempt.input_summary as {
    text_chars?: number;
    image_count?: number;
    images?: ImageSummary[];
  };
  const images = summary.images ?? [];

  return (
    <div class="flex flex-col gap-8">
      <div class="flex flex-wrap items-baseline gap-4">
        <h1 class="font-mono text-headline-xl font-extrabold tracking-tight text-on-surface">
          {attempt.attempt_id}
        </h1>
        <span class={`font-mono text-body-lg font-bold ${statusClass(attempt.status)}`}>
          {attemptStatusLabels[attempt.status] ?? attempt.status}
        </span>
      </div>

      <dl class="rounded-lg border border-outline-variant bg-surface-container-lowest px-6">
        <Row label="Fecha">{dateFormat.format(new Date(attempt.created_at))}</Row>
        <Row label="Modelo">{attempt.model_id}</Row>
        <Row label="Versión del prompt">{attempt.prompt_version}</Row>
        <Row label="Motivo de parada (stop_reason)">{attempt.stop_reason ?? '—'}</Row>
        <Row label="Tokens">
          {formatTokens(attempt.input_tokens)} de entrada · {formatTokens(attempt.output_tokens)} de
          salida
        </Row>
        <Row label="Costo aproximado">{formatCost(attempt.estimated_cost_usd)}</Row>
        <Row label="Duración">{formatDuration(attempt.duration_ms)}</Row>
        <Row label="Reintentos de boto3">
          {attempt.retry_attempts === null ? '—' : attempt.retry_attempts}
          <span class="block text-label-sm text-secondary">
            Solo errores transitorios de red o límite de velocidad; nunca por una respuesta
            inválida.
          </span>
        </Row>
        <Row label="Entrada">
          Texto: {(summary.text_chars ?? 0).toLocaleString('es-MX')} caracteres · Imágenes:{' '}
          {summary.image_count ?? 0}
          {images.length > 0 && (
            <ul class="mt-2 flex flex-col gap-1 text-label-sm">
              {images.map((image, index) => (
                <li key={index}>
                  Imagen {index + 1}: {image.original_width}×{image.original_height} px,{' '}
                  {kb(image.original_bytes)} → {image.sent_width}×{image.sent_height} px,{' '}
                  {kb(image.sent_bytes)}
                </li>
              ))}
            </ul>
          )}
          <span class="block text-label-sm text-secondary">Las imágenes no se guardan.</span>
        </Row>
        {attempt.error_reason && (
          <Row label="Error">
            <span class="font-bold text-error">{failureReason(attempt.error_reason)}</span>
            <span class="block text-secondary">
              {attempt.error_reason} · {attempt.error_message}
            </span>
          </Row>
        )}
      </dl>

      {attempt.error_detail && (
        <section class="flex flex-col gap-2">
          <h2 class="font-mono text-label-md font-bold uppercase tracking-wider">
            Error de validación exacto
          </h2>
          <pre class="overflow-x-auto rounded-lg border border-outline-variant bg-surface-container-low p-4 font-mono text-label-sm">
            {JSON.stringify(attempt.error_detail, null, 2)}
          </pre>
        </section>
      )}

      <section class="flex flex-col gap-2">
        <h2 class="font-mono text-label-md font-bold uppercase tracking-wider">
          Respuesta cruda del modelo
        </h2>
        {attempt.raw_response === null ? (
          <p class="font-mono text-body-sm text-secondary">No hubo respuesta del modelo.</p>
        ) : (
          <pre class="max-h-[40rem] overflow-auto whitespace-pre-wrap rounded-lg border border-outline-variant bg-surface-container-low p-4 font-mono text-label-sm">
            {prettyRaw(attempt.raw_response)}
          </pre>
        )}
      </section>
    </div>
  );
}
