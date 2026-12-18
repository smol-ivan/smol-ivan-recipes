/** Spanish labels for the API's enumerated values. */
import type { RecipeCategory, RecipeNoteType } from '../types/recipe';

export const categoryLabels: Record<RecipeCategory, string> = {
  comida: 'Comidas',
  crema_sopa: 'Cremas y sopas',
  guarnicion: 'Guarniciones',
  salsa: 'Salsas',
  postre: 'Postres',
  bebida: 'Bebidas',
  snack: 'Snacks',
  basicos: 'Básicos',
};

export const noteIcons: Record<RecipeNoteType, string> = {
  technique: 'skillet',
  substitution: 'published_with_changes',
  equipment: 'precision_manufacturing',
  note: 'note_alt',
};
