/** Spanish labels for the API's enumerated values. */
import type { RecipeCategory, RecipeNoteType, RecipeRole, RecipeStatus } from '../types/recipe';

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

export const roleLabels: Record<RecipeRole, string> = {
  complete: 'Platillo completo',
  protein: 'Proteína',
  base: 'Base',
  side: 'Acompañamiento',
  sauce: 'Salsa',
};

export const statusLabels: Record<RecipeStatus, string> = {
  draft: 'Borrador',
  published: 'Publicada',
};

export const noteTypeLabels: Record<RecipeNoteType, string> = {
  technique: 'Técnica',
  substitution: 'Sustitución',
  equipment: 'Equipo',
  note: 'Nota',
};
