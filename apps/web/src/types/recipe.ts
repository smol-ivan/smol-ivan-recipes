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
export type RecipeStatus = Schemas['RecipeStatus'];

// Inputs of the admin pages.
export type RecipeCreate = Schemas['RecipeCreate'];
export type RecipeUpdate = Schemas['RecipeUpdate'];
export type RecipeIngredientIn = Schemas['RecipeIngredientIn'];
export type StepIn = Schemas['StepIn'];
export type RecipeNoteIn = Schemas['RecipeNoteIn'];
export type NutritionPreviewIn = Schemas['NutritionPreviewIn'];
export type NutritionPreview = Schemas['NutritionPreview'];

export type Ingredient = Schemas['IngredientRead'];
export type IngredientCreate = Schemas['IngredientCreate'];
export type IngredientUpdate = Schemas['IngredientUpdate'];
export type IngredientSource = Schemas['IngredientSource'];
export type UnitConversionIn = Schemas['UnitConversionIn'];
export type ValidationError = Schemas['ValidationError'];

// AI ingestion and ingredient deletion.
export type IngestProposal = Schemas['IngestProposal'];
export type ProposedIngredient = Schemas['ProposedIngredient'];
export type LineStatus = Schemas['LineStatus'];
export type EstimatedNutrition = Schemas['EstimatedNutrition'];
export type IngestAttemptSummary = Schemas['IngestAttemptSummary'];
export type IngestAttemptDetail = Schemas['IngestAttemptDetail'];
export type IngestStatus = Schemas['IngestStatus'];
export type IngredientInUse = Schemas['IngredientInUse'];

// USDA FoodData Central, through the API's proxy.
export type UsdaFood = Schemas['UsdaFood'];

// Publishing the site by hand (/admin/publish).
export type PublishStatusRead = Schemas['PublishStatusRead'];
export type PublishRunRead = Schemas['PublishRunRead'];
export type PendingRecipe = Schemas['PendingRecipe'];
export type PendingChangeKind = Schemas['PendingChangeKind'];
export type PublishStatus = Schemas['PublishStatus'];
