/**
 * Catalogue code of a recipe, such as REC-007. It comes from the recipe's id, which the API never
 * reuses, so a code does not change when other recipes are added or deleted.
 */
export function recipeCode(id: number): string {
  return `REC-${String(id).padStart(3, '0')}`;
}
