/**
 * State of the recipe editor and its conversion to and from the API's bodies. Pure functions, no
 * DOM and no requests.
 */
import type {
  EstimatedNutrition,
  IngestProposal,
  RecipeCategory,
  RecipeCreate,
  RecipeDetail,
  RecipeIngredientIn,
  RecipeNoteType,
  RecipeRole,
  RecipeStatus,
} from '../../types/recipe';
import { numberOrNull, rowKey, textOrNull } from './ui';

export interface MetaState {
  title: string;
  slug: string;
  description: string;
  category: RecipeCategory;
  role: RecipeRole | '';
  servings: string;
  prepMin: string;
  cookMin: string;
  fridgeDays: string;
  freezerDays: string;
  sourceUrl: string;
  imageUrl: string;
  status: RecipeStatus;
  tags: string;
}

/** What the AI ingestion found out about a line that needs the user's attention. */
export interface IngestInfo {
  status: 'unmatched' | 'unit_missing';
  /** Why, as the API says it. */
  issue: string | null;
  /** The generic name the AI gave ("salmón" for "lomos de salmón"): what to create. */
  canonicalName: string;
  /** The same ingredient in English, to prefill the USDA search. */
  searchName: string | null;
  /** Nutrients per 100 g the model suggested for an ingredient that is not in the catalogue. */
  estimate: EstimatedNutrition | null;
}

export interface IngredientRow {
  key: string;
  ingredientId: number | null;
  ingredientName: string;
  /** Amount as the recipe states it (display_quantity). */
  quantity: string;
  unit: string;
  /** Grams sent as quantity_g. Empty: the API converts quantity and unit. */
  grams: string;
  /** "loaded" grams came from the saved recipe and are dropped when the amount changes, so the
   * API converts the new amount; "manual" grams were typed and always win. */
  gramsSource: 'loaded' | 'manual';
  note: string;
  group: string;
  optional: boolean;
  discarded: boolean;
  /** Set on lines of an AI proposal that were not fully matched. */
  ingest?: IngestInfo;
}

export interface StepRow {
  key: string;
  instruction: string;
  stage: string;
  condition: string;
}

export interface NoteRow {
  key: string;
  type: RecipeNoteType;
  relatedTo: string;
  content: string;
}

export interface FormState {
  meta: MetaState;
  ingredients: IngredientRow[];
  steps: StepRow[];
  notes: NoteRow[];
}

export const MASS_AND_VOLUME_UNITS = ['g', 'kg', 'ml', 'l'];

export function emptyIngredient(): IngredientRow {
  return {
    key: rowKey(),
    ingredientId: null,
    ingredientName: '',
    quantity: '',
    unit: '',
    grams: '',
    gramsSource: 'manual',
    note: '',
    group: '',
    optional: false,
    discarded: false,
  };
}

export function emptyStep(): StepRow {
  return { key: rowKey(), instruction: '', stage: '', condition: '' };
}

export function emptyNote(): NoteRow {
  return { key: rowKey(), type: 'note', relatedTo: '', content: '' };
}

export function emptyForm(): FormState {
  return {
    meta: {
      title: '',
      slug: '',
      description: '',
      category: 'comida',
      role: '',
      servings: '2',
      prepMin: '0',
      cookMin: '0',
      fridgeDays: '',
      freezerDays: '',
      sourceUrl: '',
      imageUrl: '',
      status: 'draft',
      tags: '',
    },
    ingredients: [emptyIngredient()],
    steps: [emptyStep()],
    notes: [],
  };
}

const text = (value: number | null | undefined) => (value == null ? '' : String(value));

export function formFromRecipe(recipe: RecipeDetail): FormState {
  return {
    meta: {
      title: recipe.title,
      slug: recipe.slug,
      description: recipe.description,
      category: recipe.category,
      role: recipe.role ?? '',
      servings: String(recipe.servings),
      prepMin: String(recipe.prep_min),
      cookMin: String(recipe.cook_min),
      fridgeDays: text(recipe.fridge_days),
      freezerDays: text(recipe.freezer_days),
      sourceUrl: recipe.source_url ?? '',
      imageUrl: recipe.image_url ?? '',
      status: recipe.status,
      tags: recipe.tags.join(', '),
    },
    ingredients: recipe.ingredients.map((line) => ({
      key: rowKey(),
      ingredientId: line.ingredient_id,
      ingredientName: line.ingredient_name,
      quantity: text(line.display_quantity),
      unit: line.display_unit ?? '',
      grams: String(line.quantity_g),
      gramsSource: 'loaded',
      note: line.note ?? '',
      group: line.group_name ?? '',
      optional: line.optional,
      discarded: line.discarded,
    })),
    steps: recipe.steps.map((step) => ({
      key: rowKey(),
      instruction: step.instruction,
      stage: step.stage_label ?? '',
      condition: step.condition_label ?? '',
    })),
    notes: recipe.notes.map((note) => ({
      key: rowKey(),
      type: note.type,
      relatedTo: note.related_to ?? '',
      content: note.content,
    })),
  };
}

/** The editor's state for an AI proposal: a draft, nothing saved, lines to review marked. */
export function formFromProposal(proposal: IngestProposal): FormState {
  return {
    meta: {
      title: proposal.title,
      slug: proposal.slug,
      description: proposal.description,
      category: proposal.category,
      role: proposal.role ?? '',
      servings: String(proposal.servings),
      prepMin: String(proposal.prep_min),
      cookMin: String(proposal.cook_min),
      fridgeDays: '',
      freezerDays: '',
      sourceUrl: proposal.source_url ?? '',
      imageUrl: '',
      status: 'draft',
      tags: proposal.tags.join(', '),
    },
    ingredients: proposal.ingredients.length
      ? proposal.ingredients.map((line) => ({
          key: rowKey(),
          ingredientId: line.ingredient_id,
          // The name as the source wrote it stays visible until a catalogue ingredient is chosen.
          ingredientName: line.ingredient_name ?? line.name,
          quantity: text(line.quantity),
          unit: line.unit ?? '',
          grams: text(line.quantity_g),
          // A line without amount (al gusto) gets a symbolic 1 g that must survive changes of
          // ingredient, so it is typed grams; the rest are converted again when they change.
          gramsSource:
            line.quantity == null && line.quantity_g != null
              ? ('manual' as const)
              : ('loaded' as const),
          note: line.note ?? '',
          group: line.group_name ?? '',
          optional: line.optional,
          discarded: false,
          ingest:
            line.status === 'matched'
              ? undefined
              : {
                  status: line.status,
                  issue: line.issue,
                  canonicalName: line.canonical_name,
                  searchName: line.search_name_en,
                  estimate: line.estimated_nutrition,
                },
        }))
      : [emptyIngredient()],
    steps: proposal.steps.length
      ? proposal.steps.map((step) => ({
          key: rowKey(),
          instruction: step.instruction,
          stage: step.stage_label ?? '',
          condition: step.condition_label ?? '',
        }))
      : [emptyStep()],
    notes: proposal.notes.map((note) => ({
      key: rowKey(),
      type: note.type,
      relatedTo: note.related_to ?? '',
      content: note.content,
    })),
  };
}

/** Changes to a row's amount or ingredient drop grams that only came from the saved recipe. */
export function withAmountChange(row: IngredientRow, changes: Partial<IngredientRow>) {
  const next = { ...row, ...changes };
  if (row.gramsSource === 'loaded' && !('grams' in changes)) next.grams = '';
  // Choosing a catalogue ingredient settles an AI line that was not in the catalogue.
  if (changes.ingredientId != null && row.ingest?.status === 'unmatched') next.ingest = undefined;
  return next;
}

/** The API line of a row, or a reason (in Spanish) why it cannot be sent yet. */
export function ingredientLine(row: IngredientRow): RecipeIngredientIn | string {
  if (row.ingredientId === null) return 'Elige un ingrediente de la lista.';
  const grams = numberOrNull(row.grams);
  const quantity = numberOrNull(row.quantity);
  const unit = textOrNull(row.unit);
  if (grams === null && (quantity === null || unit === null)) {
    return 'Escribe cantidad y unidad, o los gramos.';
  }
  return {
    ingredient_id: row.ingredientId,
    quantity_g: grams,
    display_quantity: quantity,
    display_unit: unit,
    note: textOrNull(row.note),
    group_name: textOrNull(row.group),
    optional: row.optional,
    discarded: row.discarded,
  };
}

/** Lines to send, with the row index of each, and the problems of rows that cannot be sent. */
export function ingredientLines(rows: IngredientRow[]) {
  const lines: RecipeIngredientIn[] = [];
  const rowOfLine: number[] = [];
  const problems: Record<string, string> = {};
  rows.forEach((row, index) => {
    // A row left untouched is ignored, like an empty step.
    const blank =
      row.ingredientId === null && !row.quantity.trim() && !row.unit.trim() && !row.grams.trim();
    if (blank) return;
    const line = ingredientLine(row);
    if (typeof line === 'string') {
      problems[row.key] = line;
    } else {
      lines.push(line);
      rowOfLine.push(index);
    }
  });
  return { lines, rowOfLine, problems };
}

export function tagList(tags: string): string[] {
  return tags
    .split(',')
    .map((tag) => tag.trim())
    .filter(Boolean);
}

/** The body for POST /recipes; PATCH takes the same body and replaces every field. */
export function recipeBody(form: FormState, lines: RecipeIngredientIn[]): RecipeCreate {
  const { meta } = form;
  return {
    title: meta.title.trim(),
    slug: meta.slug.trim(),
    description: meta.description.trim(),
    category: meta.category,
    role: meta.role === '' ? null : meta.role,
    servings: Number(meta.servings),
    prep_min: Number(meta.prepMin || 0),
    cook_min: Number(meta.cookMin || 0),
    fridge_days: numberOrNull(meta.fridgeDays),
    freezer_days: numberOrNull(meta.freezerDays),
    source_url: textOrNull(meta.sourceUrl),
    image_url: textOrNull(meta.imageUrl),
    status: meta.status,
    tags: tagList(meta.tags),
    ingredients: lines,
    steps: form.steps
      .filter((step) => step.instruction.trim() !== '')
      .map((step) => ({
        instruction: step.instruction.trim(),
        stage_label: textOrNull(step.stage),
        condition_label: textOrNull(step.condition),
      })),
    notes: form.notes
      .filter((note) => note.content.trim() !== '')
      .map((note) => ({
        type: note.type,
        related_to: textOrNull(note.relatedTo),
        content: note.content.trim(),
      })),
  };
}

/** A slug the API accepts (^[a-z0-9]+(-[a-z0-9]+)*$): "Pollo al limón" -> "pollo-al-limon". */
export function slugify(value: string): string {
  return value
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 200)
    .replace(/-+$/, '');
}

export const SLUG_PATTERN = '[a-z0-9]+(-[a-z0-9]+)*';
