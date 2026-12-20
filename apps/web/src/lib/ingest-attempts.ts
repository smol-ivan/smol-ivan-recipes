/** Labels (in Spanish) and formatting for the ingest attempt log. */

export const attemptStatusLabels: Record<string, string> = {
  ok: 'Correcto',
  invalid_response: 'Respuesta inválida',
  bedrock_error: 'Error de Bedrock',
  timeout: 'Tiempo agotado',
  bad_input: 'Entrada inválida',
};

/** Why an attempt failed, as a sentence for the person who ran it. */
export const failureReasons: Record<string, string> = {
  max_tokens: 'la respuesta se cortó por el límite de tokens',
  invalid_response: 'el modelo devolvió un formato inválido',
  no_tool_use: 'el modelo respondió con texto en vez de una receta',
  bedrock_error: 'Bedrock no pudo procesar la solicitud',
  timeout: 'el modelo tardó demasiado en responder',
  bad_input: 'la entrada no es válida',
};

export function failureReason(reason: string | undefined): string | undefined {
  return reason === undefined ? undefined : (failureReasons[reason] ?? reason);
}

export function detailHref(attemptId: string): string {
  return `/admin/ingesta/intentos/detalle?id=${encodeURIComponent(attemptId)}`;
}

export function formatCost(usd: number | null | undefined): string {
  if (usd === null || usd === undefined) return '—';
  const amount = usd.toLocaleString('en-US', {
    minimumFractionDigits: 3,
    maximumFractionDigits: 4,
  });
  return `≈ US$${amount}`;
}

export function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toLocaleString('es-MX', { maximumFractionDigits: 1 })} s`;
}

export function formatTokens(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : value.toLocaleString('es-MX');
}

/** The model's raw answer, indented when it is JSON and left alone when it is plain text. */
export function prettyRaw(raw: string): string {
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw;
  }
}
