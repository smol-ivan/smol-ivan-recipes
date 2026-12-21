import { useEffect, useRef, useState } from 'preact/hooks';
import { AdminApiError, ingestRecipe } from '../../lib/admin-api';
import { detailHref, failureReason } from '../../lib/ingest-attempts';
import { stashProposal } from '../../lib/ingest-proposal';
import {
  formatBytes,
  MAX_INPUT_BYTES,
  MAX_SIDE_PX,
  MAX_TOTAL_BYTES,
  shrinkImage,
} from '../../lib/shrink-image';
import { buttonClass, Field, Icon, inputClass, labelClass, messageOf, textareaClass } from './ui';

const MAX_IMAGES = 5;
const MAX_TEXT_CHARS = 20_000;
const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'image/webp'];

type Mode = 'text' | 'images';

interface Picked {
  key: string;
  file: File;
  previewUrl: string;
}

/**
 * /admin/ingesta: paste a recipe's text or upload screenshots, ask the API to read it with AI and
 * open the proposal in the editor. Nothing is saved here or by the API.
 */
export default function IngestForm() {
  const [mode, setMode] = useState<Mode>('text');
  const [text, setText] = useState('');
  const [sourceUrl, setSourceUrl] = useState('');
  const [images, setImages] = useState<Picked[]>([]);
  const [dragging, setDragging] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState<IngestFailure | null>(null);
  const [imageErrors, setImageErrors] = useState<string[]>([]);
  // Images being reduced in the browser, not yet in the list.
  const [shrinking, setShrinking] = useState(0);
  const fileInput = useRef<HTMLInputElement>(null);
  const imagesRef = useRef<Picked[]>([]);
  imagesRef.current = images;

  // Previews are object URLs: free them when the page goes away.
  useEffect(
    () => () => imagesRef.current.forEach((image) => URL.revokeObjectURL(image.previewUrl)),
    [],
  );

  async function addFiles(files: FileList | File[]) {
    const problems: string[] = [];
    const picked: File[] = [];
    for (const file of Array.from(files)) {
      if (!ACCEPTED_TYPES.includes(file.type)) {
        problems.push(`«${file.name}» no es una imagen JPG, PNG o WebP.`);
      } else if (file.size > MAX_INPUT_BYTES) {
        problems.push(`«${file.name}» pesa más de ${formatBytes(MAX_INPUT_BYTES)}.`);
      } else if (imagesRef.current.length + shrinking + picked.length >= MAX_IMAGES) {
        problems.push(`Máximo ${MAX_IMAGES} imágenes: «${file.name}» no se agregó.`);
      } else {
        picked.push(file);
      }
    }
    setImageErrors(problems);
    if (picked.length === 0) return;

    setShrinking((count) => count + picked.length);
    const accepted: Picked[] = [];
    for (const [index, original] of picked.entries()) {
      try {
        const file = await shrinkImage(original);
        accepted.push({
          key: `${original.name}-${original.size}-${original.lastModified}-${index}`,
          file,
          previewUrl: URL.createObjectURL(file),
        });
      } catch {
        problems.push(`«${original.name}» no se pudo leer como imagen.`);
      }
    }
    setShrinking((count) => count - picked.length);
    setImageErrors([...problems]);
    if (accepted.length > 0) setImages((current) => [...current, ...accepted]);
  }

  function removeImage(key: string) {
    setImages((current) => {
      const gone = current.find((image) => image.key === key);
      if (gone) URL.revokeObjectURL(gone.previewUrl);
      return current.filter((image) => image.key !== key);
    });
    setImageErrors([]);
  }

  const totalBytes = images.reduce((sum, image) => sum + image.file.size, 0);
  const tooHeavy = mode === 'images' && totalBytes > MAX_TOTAL_BYTES;
  const hasContent = mode === 'text' ? text.trim().length > 0 : images.length > 0;
  const canSubmit = hasContent && !processing && !tooHeavy && shrinking === 0;

  async function process(event: Event) {
    event.preventDefault();
    if (!canSubmit) return;
    setProcessing(true);
    setError(null);
    try {
      const proposal = await ingestRecipe({
        text: mode === 'text' ? text : '',
        sourceUrl,
        images: mode === 'images' ? images.map((image) => image.file) : [],
      });
      stashProposal(proposal);
      window.location.assign('/admin/editar?ingesta=1');
    } catch (caught) {
      setError(describeIngestError(caught));
      setProcessing(false);
    }
  }

  return (
    <form
      class="flex flex-col gap-6 rounded-lg border border-outline-variant bg-surface-container-lowest p-6 shadow-sm md:p-8"
      onSubmit={process}
      aria-busy={processing}
    >
      <div class="flex flex-wrap items-center justify-between gap-4 border-b border-surface-container pb-5">
        <div
          class="inline-flex rounded border border-outline-variant bg-surface-container-low p-1"
          role="tablist"
          aria-label="Origen de la receta"
        >
          <TabButton
            selected={mode === 'text'}
            icon="edit_note"
            label="Pegar texto"
            onSelect={() => setMode('text')}
            disabled={processing}
          />
          <TabButton
            selected={mode === 'images'}
            icon="image"
            label={`Capturas${images.length ? ` (${images.length})` : ''}`}
            onSelect={() => setMode('images')}
            disabled={processing}
          />
        </div>
        <p class="font-mono text-label-sm text-secondary">
          Solo se envía la pestaña activa. Nada se guarda hasta que lo revises.
        </p>
      </div>

      {mode === 'text' ? (
        <Field
          label="Texto de la receta"
          hint="El copy de una descripción o un comentario, o tus apuntes."
        >
          <textarea
            class={`${textareaClass} min-h-48 leading-relaxed`}
            rows={9}
            value={text}
            maxLength={MAX_TEXT_CHARS}
            onInput={(e) => setText(e.currentTarget.value)}
            disabled={processing}
          />
          <span class="self-end font-mono text-label-sm text-secondary">
            {text.length.toLocaleString('es-MX')} / {MAX_TEXT_CHARS.toLocaleString('es-MX')}{' '}
            caracteres
          </span>
        </Field>
      ) : (
        <div class="flex flex-col gap-4">
          <span class={labelClass}>Capturas de pantalla</span>
          <div
            class={`flex flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed p-8 text-center transition-colors ${dragging ? 'border-primary bg-primary/5' : 'border-outline-variant bg-surface-container-low/40'}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              if (e.dataTransfer?.files) void addFiles(e.dataTransfer.files);
            }}
          >
            <Icon name="cloud_upload" class="!text-4xl text-secondary" />
            <p class="font-mono text-body-md font-bold text-on-surface">
              Arrastra hasta {MAX_IMAGES} capturas aquí
            </p>
            <p class="font-mono text-label-sm text-secondary">
              JPG, PNG o WebP. Se reducen en tu navegador a {MAX_SIDE_PX} px por el lado mayor
              (hasta {formatBytes(MAX_TOTAL_BYTES)} entre todas) y no se guardan.
            </p>
            <input
              ref={fileInput}
              type="file"
              class="hidden"
              accept={ACCEPTED_TYPES.join(',')}
              multiple
              onChange={(e) => {
                if (e.currentTarget.files) void addFiles(e.currentTarget.files);
                // Allow picking the same file again after removing it.
                e.currentTarget.value = '';
              }}
            />
            <button
              type="button"
              class={buttonClass('ghost')}
              onClick={() => fileInput.current?.click()}
              disabled={processing || images.length + shrinking >= MAX_IMAGES}
            >
              Examinar archivos
            </button>
          </div>

          {shrinking > 0 && (
            <p role="status" class="inline-flex items-center gap-2 font-mono text-label-sm">
              <Icon name="progress_activity" class="animate-spin" />
              Reduciendo {shrinking === 1 ? 'la imagen' : `${shrinking} imágenes`}…
            </p>
          )}

          {images.length > 0 && (
            <p class={`font-mono text-label-sm ${tooHeavy ? 'text-error' : 'text-secondary'}`}>
              {formatBytes(totalBytes)} de {formatBytes(MAX_TOTAL_BYTES)}
            </p>
          )}

          {tooHeavy && (
            <p role="alert" class="text-body-sm text-error">
              Las capturas pesan {formatBytes(totalBytes)} juntas; el máximo es{' '}
              {formatBytes(MAX_TOTAL_BYTES)}. Quita alguna antes de procesar.
            </p>
          )}

          {imageErrors.length > 0 && (
            <ul role="alert" class="text-body-sm text-error">
              {imageErrors.map((message) => (
                <li key={message}>{message}</li>
              ))}
            </ul>
          )}

          {images.length > 0 && (
            <ul class="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-5">
              {images.map((image, index) => (
                <li
                  key={image.key}
                  class="relative overflow-hidden rounded border border-outline-variant bg-surface-container-low"
                >
                  <img
                    src={image.previewUrl}
                    alt={`Captura ${index + 1}: ${image.file.name}`}
                    class="aspect-[3/4] w-full object-cover"
                  />
                  <button
                    type="button"
                    class="absolute right-1 top-1 inline-flex size-7 items-center justify-center rounded-full bg-on-surface/80 text-surface hover:bg-error"
                    aria-label={`Quitar la captura ${index + 1}`}
                    onClick={() => removeImage(image.key)}
                    disabled={processing}
                  >
                    <Icon name="close" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <Field label="URL de origen" hint="Opcional: el post o video de donde salió. No se descarga.">
        <input
          class={inputClass}
          type="url"
          placeholder="https://…"
          value={sourceUrl}
          maxLength={500}
          onInput={(e) => setSourceUrl(e.currentTarget.value)}
          disabled={processing}
        />
      </Field>

      <div class="flex flex-col items-start justify-between gap-4 border-t border-surface-container pt-5 sm:flex-row sm:items-center">
        <div class="min-w-0 flex-1 text-body-sm" aria-live="polite">
          {processing && (
            <p role="status" class="inline-flex items-center gap-2 font-mono text-label-md">
              <Icon name="progress_activity" class="animate-spin" />
              Leyendo la receta con IA… puede tardar hasta medio minuto.
            </p>
          )}
          {error && (
            <div role="alert" class="flex flex-col gap-1 text-error">
              <p class="whitespace-pre-line">{error.message}</p>
              {error.attemptId && (
                <p class="font-mono text-label-sm">
                  Intento <span class="font-bold">{error.attemptId}</span> ·{' '}
                  <a class="underline" href={detailHref(error.attemptId)}>
                    Ver detalle
                  </a>
                </p>
              )}
            </div>
          )}
        </div>
        <button
          type="submit"
          class={`${buttonClass('primary')} h-11 w-full px-6 sm:w-auto`}
          disabled={!canSubmit}
        >
          {processing ? 'Procesando…' : 'Procesar'}
          {!processing && <Icon name="arrow_forward" />}
        </button>
      </div>
    </form>
  );
}

function TabButton(props: {
  selected: boolean;
  icon: string;
  label: string;
  onSelect: () => void;
  disabled: boolean;
}) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={props.selected}
      class={`inline-flex items-center gap-2 rounded px-4 py-2 font-mono text-label-md transition-colors disabled:cursor-not-allowed ${props.selected ? 'bg-primary font-bold text-on-primary shadow-sm' : 'text-secondary hover:text-on-surface'}`}
      onClick={props.onSelect}
      disabled={props.disabled}
    >
      <Icon name={props.icon} />
      {props.label}
    </button>
  );
}

interface IngestFailure {
  message: string;
  attemptId?: string;
}

/** A clear message in Spanish for a failed ingestion, with the attempt code to look it up. */
function describeIngestError(error: unknown): IngestFailure {
  if (!(error instanceof AdminApiError)) return { message: messageOf(error) };
  const attemptId = error.attemptId;
  const why = failureReason(error.reason);
  if (attemptId && why) {
    // Nothing is retried on its own: the person reads the detail and decides.
    const extra = error.reason === 'bad_input' ? `: ${error.message}` : '';
    return {
      message: `No se pudo leer la receta: ${why}${extra}. No se reintentó automáticamente.`,
      attemptId,
    };
  }
  if (error.status === undefined) return { message: error.message };
  return { message: `El API respondió ${error.status}: ${error.message}`, attemptId };
}
