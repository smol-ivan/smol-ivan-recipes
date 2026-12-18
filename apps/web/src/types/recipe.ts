/**
 * Recipe types, taken from the API's OpenAPI schema. Do not write them by hand: regenerate
 * `api.gen.ts` with `pnpm --filter ./apps/web gen:api-types` when the API changes.
 */
import type { components } from './api.gen';

type Schemas = components['schemas'];

export type RecipeSummary = Schemas['RecipeSummary'];
export type RecipeDetail = Schemas['RecipeDetail'];
export type RecipeCategory = Schemas['RecipeCategory'];
export type RecipeRole = Schemas['RecipeRole'];
export type RecipeIngredient = Schemas['RecipeIngredientRead'];
export type RecipeStep = Schemas['StepRead'];
export type RecipeNote = Schemas['RecipeNoteRead'];
export type RecipeNoteType = Schemas['NoteType'];
export type RecipeNutrition = Schemas['RecipeNutritionRead'];
export type NutritionValues = Schemas['NutritionValues'];
