"""Schemas of the AI ingestion: what the model may answer, and what the API proposes.

``RecipeDraft`` is the only shape Claude can answer with: its JSON Schema is the input schema of
the forced tool call (see ``app.ingest.bedrock``). ``IngestProposal`` is the API response: the
draft with each ingredient matched against the catalog. Nothing here is ever saved (D50).
"""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import NoteType, RecipeCategory, RecipeRole
from app.schemas.common import JsonDecimal

# --- What the model answers ----------------------------------------------------------------

_Text = Annotated[str, Field(min_length=1, max_length=2000)]


class _Strict(BaseModel):
    # additionalProperties: false in the JSON Schema, and extra keys fail validation.
    model_config = ConfigDict(extra="forbid")


class EstimatedNutrients(_Strict):
    """Nutrients per 100 g of an ingredient, estimated by the model from general knowledge."""

    kcal: Annotated[float, Field(ge=0, le=1000)]
    protein_g: Annotated[float, Field(ge=0, le=100)]
    carbs_g: Annotated[float, Field(ge=0, le=100)]
    fat_g: Annotated[float, Field(ge=0, le=100)]
    fiber_g: Annotated[float, Field(ge=0, le=100)]
    sugar_g: Annotated[float, Field(ge=0, le=100)]
    sodium_mg: Annotated[float, Field(ge=0, le=40_000)]


class DraftIngredient(_Strict):
    name: _Text = Field(
        description="Ingredient name exactly as the source writes it, without the amount."
    )
    canonical_name: _Text = Field(
        description=(
            "The generic ingredient, in Spanish, singular, lowercase and without preparation, "
            'for matching a catalog: "lomos de salmón" → "salmón", '
            '"dientes de ajo picados" → "ajo".'
        )
    )
    search_name_en: _Text | None = Field(
        default=None,
        description=(
            "The generic ingredient in English, singular, lowercase and without preparation, to "
            'search a food database such as USDA: "jitomate" → "tomato", '
            '"pechuga de pollo" → "chicken breast".'
        ),
    )
    quantity: Annotated[float, Field(gt=0, le=1_000_000)] | None = Field(
        default=None,
        description='Numeric amount; null when the source gives none (for example "al gusto").',
    )
    unit: Annotated[str, Field(min_length=1, max_length=50)] | None = Field(
        default=None,
        description=(
            'Unit of the amount, singular and lowercase: "g", "kg", "ml", "l", "cucharada", '
            '"cucharadita", "taza", "diente", "pieza". Null for a bare count or no amount.'
        ),
    )
    note: _Text | None = Field(default=None, description='Preparation remark, e.g. "picado".')
    group_name: _Text | None = Field(
        default=None, description='Heading the ingredient is listed under, e.g. "Para la salsa".'
    )
    optional: bool = False
    estimated_nutrition: EstimatedNutrients | None = Field(
        default=None,
        description="Your estimate per 100 g of this ingredient, as it is raw or as listed.",
    )


class DraftStep(_Strict):
    instruction: Annotated[str, Field(min_length=1, max_length=5000)]
    stage_label: Annotated[str, Field(min_length=1, max_length=100)] | None = Field(
        default=None, description='Short stage heading in capitals, e.g. "SELLADO".'
    )
    condition_label: Annotated[str, Field(min_length=1, max_length=100)] | None = Field(
        default=None, description='Heat and time, e.g. "Fuego medio · 5 min".'
    )


class DraftNote(_Strict):
    type: NoteType
    related_to: _Text | None = Field(default=None, description="Ingredient or step it refers to.")
    content: Annotated[str, Field(min_length=1, max_length=5000)]


class RecipeDraft(_Strict):
    """The recipe found in the content. Write every text in Spanish."""

    title: Annotated[str, Field(min_length=1, max_length=200)]
    description: Annotated[str, Field(max_length=2000)] = Field(
        default="", description="One or two sentences."
    )
    category: RecipeCategory
    role: RecipeRole | None = Field(
        default=None,
        description=(
            "complete: a full meal; protein, base, side: part of a plate; sauce. Null if unclear."
        ),
    )
    servings: Annotated[int, Field(gt=0, le=1000)] = Field(
        description="Servings the recipe yields; 1 if the source does not say."
    )
    prep_min: Annotated[int, Field(ge=0, le=10_000)] = 0
    cook_min: Annotated[int, Field(ge=0, le=10_000)] = 0
    ingredients: Annotated[list[DraftIngredient], Field(max_length=100)]
    steps: Annotated[list[DraftStep], Field(max_length=100)]
    notes: Annotated[list[DraftNote], Field(max_length=50)] = Field(default_factory=list)
    tags: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=50)]], Field(max_length=10)
    ] = Field(default_factory=list, description="Short lowercase tags, e.g. pescado, rápido.")


# --- What the API proposes -----------------------------------------------------------------


class LineStatus(StrEnum):
    MATCHED = "matched"
    UNMATCHED = "unmatched"
    UNIT_MISSING = "unit_missing"


class EstimatedNutrition(BaseModel):
    """Nutrients per 100 g suggested by the model for an ingredient that is not in the catalog.
    They are never stored on their own: the user confirms or corrects them in the form that
    creates the ingredient."""

    estimated_by_ai: Literal[True] = True
    kcal: JsonDecimal
    protein_g: JsonDecimal
    carbs_g: JsonDecimal
    fat_g: JsonDecimal
    fiber_g: JsonDecimal
    sugar_g: JsonDecimal
    sodium_mg: JsonDecimal


class ProposedIngredient(BaseModel):
    name: str = Field(description="As the source writes it, to show to the user.")
    canonical_name: str = Field(
        description="The generic name the model gave (singular, no preparation): the name to "
        "use when the ingredient has to be created."
    )
    search_name_en: str | None = Field(
        description="The generic name in English the model gave, to prefill the USDA search."
    )
    quantity: JsonDecimal | None = Field(
        description="Amount as the source states it; null when it gives none."
    )
    unit: str | None
    note: str | None
    group_name: str | None
    optional: bool
    status: LineStatus = Field(
        description=(
            "matched: in the catalog and converted to grams. unmatched: not in the catalog. "
            "unit_missing: in the catalog, but the amount cannot be converted to grams."
        )
    )
    ingredient_id: int | None = Field(description="Catalog ingredient; null when unmatched.")
    ingredient_name: str | None = Field(description="Catalog name of the matched ingredient.")
    quantity_g: JsonDecimal | None = Field(
        description=(
            "Grams, when matched. A line with no amount ('al gusto') is optional and gets a "
            "symbolic 1 g, whether or not it is matched, which does not count in nutrition."
        )
    )
    issue: str | None = Field(description="Why the line is unmatched or unit_missing.")
    estimated_nutrition: EstimatedNutrition | None = Field(
        description="Only for unmatched lines, when the model suggested values."
    )


class ProposedStep(BaseModel):
    instruction: str
    stage_label: str | None
    condition_label: str | None


class ProposedNote(BaseModel):
    type: NoteType
    related_to: str | None
    content: str


class TokenUsage(BaseModel):
    input_tokens: int
    output_tokens: int
    model_id: str


class IngestErrorDetail(BaseModel):
    message: str
    # max_tokens, invalid_response, no_tool_use, bedrock_error, timeout or bad_input.
    reason: str
    attempt_id: str


class IngestErrorResponse(BaseModel):
    """The body of an error of ``POST /ingest``: the attempt can be looked up with its id."""

    detail: IngestErrorDetail


class IngestProposal(BaseModel):
    """A recipe to review. Nothing is saved: the client opens it in the editor."""

    source_url: str | None
    slug: str = Field(description="Unused by any recipe at the moment of the request.")
    title: str
    description: str
    category: RecipeCategory
    role: RecipeRole | None
    servings: int
    prep_min: int
    cook_min: int
    ingredients: list[ProposedIngredient]
    steps: list[ProposedStep]
    notes: list[ProposedNote]
    tags: list[str]
    warnings: list[str]
    usage: TokenUsage
    attempt_id: str = Field(description="Id of the ingest attempt that produced this proposal.")


def to_decimal(value: float) -> Decimal:
    """A float from the model as a Decimal that does not carry binary noise."""
    return Decimal(str(value))
