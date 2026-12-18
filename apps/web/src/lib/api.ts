/**
 * Small client for the recipes API, used at build time by the static pages.
 * The base URL comes from the API_URL environment variable (see .env.example).
 */
import { API_URL } from 'astro:env/server';
import type { components } from '../types/api.gen';

type RecipeSummary = components['schemas']['RecipeSummary'];
type RecipeDetail = components['schemas']['RecipeDetail'];

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status?: number,
    options?: ErrorOptions,
  ) {
    super(message, options);
    this.name = 'ApiError';
  }
}

async function get<T>(path: string): Promise<T> {
  const url = new URL(path, API_URL);
  let response: Response;
  try {
    response = await fetch(url, { headers: { Accept: 'application/json' } });
  } catch (cause) {
    throw new ApiError(`Cannot reach the API at ${url} (is it running? check API_URL)`, undefined, {
      cause,
    });
  }
  if (!response.ok) {
    throw new ApiError(`GET ${url} answered ${response.status}`, response.status);
  }
  return (await response.json()) as T;
}

// The API's largest page size.
const PAGE_SIZE = 200;

/** Every published recipe, newest first (the API's order). */
export async function listRecipes(): Promise<RecipeSummary[]> {
  const recipes: RecipeSummary[] = [];
  for (let offset = 0; ; offset += PAGE_SIZE) {
    const page = await get<RecipeSummary[]>(
      `/recipes?status=published&limit=${PAGE_SIZE}&offset=${offset}`,
    );
    recipes.push(...page);
    if (page.length < PAGE_SIZE) return recipes;
  }
}

/** A recipe with its ingredients, steps, notes and computed nutrition. */
export function getRecipe(slug: string): Promise<RecipeDetail> {
  return get<RecipeDetail>(`/recipes/${encodeURIComponent(slug)}`);
}
