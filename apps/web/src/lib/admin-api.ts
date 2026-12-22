/**
 * Browser client for the recipes API, used by the admin islands (/admin). The base URL comes from
 * PUBLIC_API_URL: an absolute URL (locally, where the API must allow this site's origin in
 * CORS_ORIGINS) or a path on this same origin (`/api` behind CloudFront, no CORS).
 *
 * Every request carries the Cognito access token (src/lib/auth.ts). If the API answers 401, the
 * client refreshes the token once and retries; if that fails, it goes to the sign-in page.
 */
import { PUBLIC_API_URL } from 'astro:env/client';
import { getAccessToken, renewAfterRejection } from './auth';
import type {
  Ingredient,
  IngestAttemptDetail,
  IngestAttemptSummary,
  IngestProposal,
  IngredientCreate,
  IngredientInUse,
  IngredientUpdate,
  NutritionPreview,
  NutritionPreviewIn,
  PublishRunRead,
  PublishStatusRead,
  RecipeCreate,
  RecipeDetail,
  RecipeSummary,
  RecipeUpdate,
  UsdaFood,
  ValidationError,
} from '../types/recipe';

/** A unit the API could not convert to grams for one ingredient line. */
export interface UnitProblem {
  index: number;
  ingredientId: number;
  ingredientName: string;
  unit: string;
}

export class AdminApiError extends Error {
  constructor(
    message: string,
    /** HTTP status; undefined when the API could not be reached. */
    readonly status?: number,
    /** Validation errors of a 422, as the API sends them. */
    readonly details: ValidationError[] = [],
    options?: ErrorOptions,
    /** The parsed response body, for errors that carry more than a message. */
    readonly body?: unknown,
  ) {
    super(message, options);
    this.name = 'AdminApiError';
  }

  /** Id of the ingest attempt, when the error comes from POST /ingest. */
  get attemptId(): string | undefined {
    return ingestDetail(this.body)?.attempt_id;
  }

  /** Why the ingestion failed (max_tokens, invalid_response, timeout...). */
  get reason(): string | undefined {
    return ingestDetail(this.body)?.reason;
  }

  /** Ingredient lines whose unit has no conversion to grams. */
  get unitProblems(): UnitProblem[] {
    return this.details.filter(isUnitError).map((detail) => {
      const ctx = detail.ctx as unknown as UnitErrorContext;
      return {
        index: Number(detail.loc[2]),
        ingredientId: ctx.ingredient_id,
        ingredientName: ctx.ingredient_name,
        unit: ctx.unit,
      };
    });
  }
}

interface IngestErrorDetail {
  message: string;
  reason: string;
  attempt_id: string;
}

/** The `detail` object that POST /ingest errors carry; undefined for any other error. */
function ingestDetail(body: unknown): IngestErrorDetail | undefined {
  const detail = (body as { detail?: unknown } | null)?.detail;
  const isObject = typeof detail === 'object' && detail !== null && !Array.isArray(detail);
  return isObject && 'attempt_id' in detail ? (detail as IngestErrorDetail) : undefined;
}

interface UnitErrorContext {
  ingredient_id: number;
  ingredient_name: string;
  unit: string;
}

function isUnitError(detail: ValidationError): boolean {
  return detail.type === 'unit_conversion' && detail.ctx !== undefined;
}

/** Spanish names for the body fields the API may report errors on. */
const fieldLabels: Record<string, string> = {
  slug: 'slug',
  title: 'título',
  description: 'descripción',
  category: 'categoría',
  role: 'rol',
  servings: 'porciones',
  prep_min: 'preparación',
  cook_min: 'cocción',
  fridge_days: 'días en refri',
  freezer_days: 'días en congelador',
  image_url: 'URL de imagen',
  source_url: 'URL de origen',
  status: 'status',
  tags: 'etiquetas',
  ingredients: 'ingrediente',
  steps: 'paso',
  notes: 'nota',
  display_quantity: 'cantidad',
  display_unit: 'unidad',
  quantity_g: 'gramos',
  instruction: 'instrucción',
  content: 'texto',
  name: 'nombre',
  unit_conversions: 'conversión',
  grams: 'gramos',
  unit: 'unidad',
  density_g_per_ml: 'densidad',
};

/** "ingrediente 2 · cantidad" for loc ["body", "ingredients", 1, "display_quantity"]. */
function describeLocation(loc: (string | number)[]): string {
  return loc
    .slice(loc[0] === 'body' ? 1 : 0)
    .map((part) => (typeof part === 'number' ? String(part + 1) : (fieldLabels[part] ?? part)))
    .join(' ')
    .replace(/ (\d+) /g, ' $1 · ');
}

/** A message in Spanish for one validation error. */
export function describeValidationError(detail: ValidationError): string {
  if (isUnitError(detail)) {
    const ctx = detail.ctx as unknown as UnitErrorContext;
    return (
      `«${ctx.ingredient_name}» no tiene conversión de «${ctx.unit}» a gramos. Agrégala al ` +
      'ingrediente (o una densidad, para ml y l), o escribe los gramos.'
    );
  }
  const where = describeLocation(detail.loc);
  return where ? `${where}: ${detail.msg}` : detail.msg;
}

function errorFrom(method: string, status: number, data: unknown): AdminApiError {
  const detail = (data as { detail?: unknown } | null)?.detail;
  if (Array.isArray(detail)) {
    const details = detail as ValidationError[];
    return new AdminApiError(
      details.map(describeValidationError).join('\n'),
      status,
      details,
      undefined,
      data,
    );
  }
  const text =
    typeof detail === 'string'
      ? detail
      : (ingestDetail(data)?.message ?? `${method} respondió ${status}`);
  return new AdminApiError(text, status, [], undefined, data);
}

interface RequestOptions {
  /** Cancel the request after this many milliseconds. */
  timeoutMs?: number;
}

/**
 * `path` (`/recipes?...`) under PUBLIC_API_URL, keeping the base's own path: `new URL(path, base)`
 * would drop the `/api` of `/api` or `https://host/api`, and a relative base needs this origin.
 */
function apiUrl(path: string): URL {
  const base = new URL(PUBLIC_API_URL, window.location.origin);
  return new URL(base.pathname.replace(/\/$/, '') + path, base);
}

/** A JSON body, or a FormData (multipart: the browser sets the Content-Type with its boundary). */
async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  { timeoutMs }: RequestOptions = {},
): Promise<T> {
  let token = await getAccessToken();
  let response = await send(method, path, body, token, timeoutMs);
  // An expired or revoked token: refresh once and retry (a FormData body can be sent again).
  if (response.status === 401 && token !== null) {
    token = await renewAfterRejection();
    response = await send(method, path, body, token, timeoutMs);
  }
  if (response.status === 204) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) throw errorFrom(method, response.status, data);
  return data as T;
}

async function send(
  method: string,
  path: string,
  body: unknown,
  token: string | null,
  timeoutMs: number | undefined,
): Promise<Response> {
  const url = apiUrl(path);
  const isForm = body instanceof FormData;
  try {
    return await fetch(url, {
      method,
      headers: {
        Accept: 'application/json',
        ...(token === null ? {} : { Authorization: `Bearer ${token}` }),
        ...(body === undefined || isForm ? {} : { 'Content-Type': 'application/json' }),
      },
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
      signal: timeoutMs === undefined ? undefined : AbortSignal.timeout(timeoutMs),
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === 'TimeoutError') {
      throw new AdminApiError('El API tardó demasiado en responder. Intenta de nuevo.', 504);
    }
    throw new AdminApiError(
      `No se pudo conectar con el API en ${url.origin}. ¿Está corriendo? Revisa PUBLIC_API_URL ` +
        'y que CORS_ORIGINS del API incluya este sitio.',
      undefined,
      [],
      { cause },
    );
  }
}

const PAGE_SIZE = 200;

/** Every recipe, drafts included, newest first. */
export async function listAllRecipes(): Promise<RecipeSummary[]> {
  const recipes: RecipeSummary[] = [];
  for (let offset = 0; ; offset += PAGE_SIZE) {
    const page = await request<RecipeSummary[]>(
      'GET',
      `/recipes?status=draft&status=published&limit=${PAGE_SIZE}&offset=${offset}`,
    );
    recipes.push(...page);
    if (page.length < PAGE_SIZE) return recipes;
  }
}

export function getRecipe(slug: string): Promise<RecipeDetail> {
  return request('GET', `/recipes/${encodeURIComponent(slug)}`);
}

export function createRecipe(body: RecipeCreate): Promise<RecipeDetail> {
  return request('POST', '/recipes', body);
}

export function updateRecipe(slug: string, body: RecipeUpdate): Promise<RecipeDetail> {
  return request('PATCH', `/recipes/${encodeURIComponent(slug)}`, body);
}

export function deleteRecipe(slug: string): Promise<void> {
  return request('DELETE', `/recipes/${encodeURIComponent(slug)}`);
}

export function previewNutrition(body: NutritionPreviewIn): Promise<NutritionPreview> {
  return request('POST', '/recipes/nutrition-preview', body);
}

/** Ingredients whose name or an alias contains ``q``, ignoring case and accents. */
export function searchIngredients(q: string, limit = 8): Promise<Ingredient[]> {
  const params = new URLSearchParams({ q, limit: String(limit) });
  return request('GET', `/ingredients?${params}`);
}

/** The whole ingredient catalogue (it is small), by name. */
export async function listAllIngredients(): Promise<Ingredient[]> {
  const ingredients: Ingredient[] = [];
  for (let offset = 0; ; offset += 500) {
    const page = await request<Ingredient[]>('GET', `/ingredients?limit=500&offset=${offset}`);
    ingredients.push(...page);
    if (page.length < 500) return ingredients;
  }
}

/** Ingredients whose nutrients come from any of ``sources`` (the ones to review: ai, manual). */
export async function listIngredientsBySource(sources: string[]): Promise<Ingredient[]> {
  const ingredients: Ingredient[] = [];
  for (let offset = 0; ; offset += 500) {
    const params = new URLSearchParams({ limit: '500', offset: String(offset) });
    for (const source of sources) params.append('source', source);
    const page = await request<Ingredient[]>('GET', `/ingredients?${params}`);
    ingredients.push(...page);
    if (page.length < 500) return ingredients;
  }
}

/** Generic foods of USDA FoodData Central (in English) with their nutrients per 100 g. */
export async function searchUsda(q: string): Promise<UsdaFood[]> {
  const params = new URLSearchParams({ q });
  const response = await request<{ foods: UsdaFood[] }>(
    'GET',
    `/nutrition-sources/usda/search?${params}`,
    undefined,
    { timeoutMs: 20_000 },
  );
  return response.foods;
}

export function createIngredient(body: IngredientCreate): Promise<Ingredient> {
  return request('POST', '/ingredients', body);
}

export function updateIngredient(id: number, body: IngredientUpdate): Promise<Ingredient> {
  return request('PATCH', `/ingredients/${id}`, body);
}

export function deleteIngredient(id: number): Promise<void> {
  return request('DELETE', `/ingredients/${id}`);
}

/** The recipes that block deleting an ingredient, from the 409 of ``deleteIngredient``. */
export function recipesUsingIngredient(error: unknown): IngredientInUse['recipes'] {
  if (!(error instanceof AdminApiError) || error.status !== 409) return [];
  const recipes = (error.body as Partial<IngredientInUse> | null)?.recipes;
  return Array.isArray(recipes) ? recipes : [];
}

/** A slug like ``base-2`` that no recipe has yet, or null if the first few are taken. */
export async function suggestFreeSlug(base: string): Promise<string | null> {
  for (let n = 2; n <= 20; n += 1) {
    const candidate = `${base}-${n}`;
    try {
      await getRecipe(candidate);
    } catch (error) {
      if (error instanceof AdminApiError && error.status === 404) return candidate;
      throw error;
    }
  }
  return null;
}

/** Ask the AI to read a recipe from text and/or screenshots. Saves nothing: it is a proposal. */
export function ingestRecipe(input: {
  text: string;
  sourceUrl: string;
  images: File[];
}): Promise<IngestProposal> {
  const form = new FormData();
  if (input.text.trim()) form.append('text', input.text);
  if (input.sourceUrl.trim()) form.append('source_url', input.sourceUrl.trim());
  for (const image of input.images) form.append('images', image);
  // The API gives the model 25 s and API Gateway cuts the request at 30 s.
  return request('POST', '/ingest', form, { timeoutMs: 35_000 });
}

/** The latest ingest attempts, newest first. */
export function listIngestAttempts(limit = 100): Promise<IngestAttemptSummary[]> {
  return request('GET', `/ingest/attempts?limit=${limit}`);
}

export function getIngestAttempt(attemptId: string): Promise<IngestAttemptDetail> {
  return request('GET', `/ingest/attempts/${encodeURIComponent(attemptId)}`);
}

/** Pending changes of the public site and the last deploy (followed on GitHub while it runs). */
export function getPublishStatus(): Promise<PublishStatusRead> {
  return request('GET', '/admin/publish/status', undefined, { timeoutMs: 20_000 });
}

/** Launch the site deploy. The pending changes are cleared only when it succeeds. */
export function publishChanges(): Promise<PublishRunRead> {
  return request('POST', '/admin/publish', undefined, { timeoutMs: 20_000 });
}
