from datetime import datetime
from typing import Annotated, ClassVar, Self

from pydantic import BaseModel, Field, model_validator

from app.models.enums import NoteType, RecipeCategory, RecipeRole, RecipeStatus
from app.models.recipe import SLUG_PATTERN
from app.schemas.common import JsonDecimal, NonEmptyStr, PositiveQuantity

Slug = Annotated[str, Field(pattern=SLUG_PATTERN, max_length=200, examples=["pollo-al-limon"])]
Minutes = Annotated[int, Field(ge=0, le=10_000)]
Days = Annotated[int, Field(ge=0, le=3650)]
LongText = Annotated[str, Field(max_length=10_000)]
Servings = Annotated[int, Field(gt=0, le=1000)]


# --- Input ---------------------------------------------------------------------------------


class RecipeIngredientIn(BaseModel):
    """One ingredient line. Send ``quantity_g``, or ``display_quantity`` and ``display_unit`` for
    the server to convert to grams with the ingredient's unit conversions or density. When all
    three are sent, ``quantity_g`` is kept as given."""

    ingredient_id: int = Field(description="Id of an existing ingredient.")
    quantity_g: PositiveQuantity | None = Field(
        default=None,
        description=(
            "Canonical amount in grams. Leave it out to have it computed from display_quantity "
            "and display_unit."
        ),
    )
    display_quantity: PositiveQuantity | None = Field(
        default=None, description="Amount as the recipe states it, for example 1."
    )
    display_unit: NonEmptyStr | None = Field(
        default=None, description='Unit as the recipe states it, for example "diente".'
    )
    note: NonEmptyStr | None = None
    group_name: NonEmptyStr | None = Field(default=None, description="Ingredient group heading.")
    optional: bool = Field(default=False, description="Optional ingredients add no nutrition.")
    discarded: bool = Field(
        default=False,
        description=(
            "Strained or thrown away, not eaten (for example the kombu of a broth). Listed and "
            "bought, but adds no nutrition."
        ),
    )

    @model_validator(mode="after")
    def _needs_an_amount(self) -> Self:
        if self.quantity_g is None and (self.display_quantity is None or self.display_unit is None):
            raise ValueError("send quantity_g, or display_quantity and display_unit to convert")
        return self


class StepIn(BaseModel):
    instruction: Annotated[str, Field(min_length=1, max_length=10_000)]
    stage_label: NonEmptyStr | None = Field(default=None, examples=["SELLADO"])
    condition_label: NonEmptyStr | None = Field(default=None, examples=["Fuego medio · 5 min"])


class RecipeNoteIn(BaseModel):
    type: NoteType
    related_to: NonEmptyStr | None = Field(default=None, examples=["Mirin"])
    content: Annotated[str, Field(min_length=1, max_length=10_000)]


class NutritionPreviewIn(BaseModel):
    """The parts of a recipe that its nutrition depends on."""

    servings: Servings
    ingredients: list[RecipeIngredientIn] = Field(default_factory=list)


class RecipeCreate(BaseModel):
    """A new recipe. List order sets the position of ingredients, steps and notes."""

    slug: Slug
    title: NonEmptyStr
    description: LongText = ""
    category: RecipeCategory
    role: RecipeRole | None = None
    servings: Servings
    prep_min: Minutes = 0
    cook_min: Minutes = 0
    fridge_days: Days | None = None
    freezer_days: Days | None = None
    image_url: NonEmptyStr | None = None
    source_url: NonEmptyStr | None = None
    status: RecipeStatus = RecipeStatus.DRAFT
    tags: list[NonEmptyStr] = Field(default_factory=list)
    ingredients: list[RecipeIngredientIn] = Field(default_factory=list)
    steps: list[StepIn] = Field(default_factory=list)
    notes: list[RecipeNoteIn] = Field(default_factory=list)


class RecipeUpdate(BaseModel):
    """Partial update. ``tags``, ``ingredients``, ``steps`` and ``notes``, when given, replace
    the whole list."""

    slug: Slug | None = None
    title: NonEmptyStr | None = None
    description: LongText | None = None
    category: RecipeCategory | None = None
    role: RecipeRole | None = None
    servings: Servings | None = None
    prep_min: Minutes | None = None
    cook_min: Minutes | None = None
    fridge_days: Days | None = None
    freezer_days: Days | None = None
    image_url: NonEmptyStr | None = None
    source_url: NonEmptyStr | None = None
    status: RecipeStatus | None = None
    tags: list[NonEmptyStr] | None = None
    ingredients: list[RecipeIngredientIn] | None = None
    steps: list[StepIn] | None = None
    notes: list[RecipeNoteIn] | None = None

    # Fields that may be set to null; the rest are required columns.
    _NULLABLE: ClassVar[frozenset[str]] = frozenset(
        {"role", "fridge_days", "freezer_days", "image_url", "source_url"}
    )

    @model_validator(mode="after")
    def _reject_null_for_required(self) -> Self:
        for field in self.model_fields_set - self._NULLABLE:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


# --- Output --------------------------------------------------------------------------------


class NutritionValues(BaseModel):
    kcal: JsonDecimal = Field(description="Energy (kcal), whole number.")
    protein_g: JsonDecimal = Field(description="Protein (g), one decimal.")
    carbs_g: JsonDecimal = Field(description="Carbohydrates (g), one decimal.")
    fat_g: JsonDecimal = Field(description="Total fat (g), one decimal.")
    fiber_g: JsonDecimal = Field(description="Dietary fibre (g), one decimal.")
    sugar_g: JsonDecimal = Field(description="Total sugars (g), one decimal.")
    sodium_mg: JsonDecimal = Field(description="Sodium (mg), whole number.")


class RecipeNutritionRead(BaseModel):
    """Computed from the ingredients on every request; never stored. Optional and discarded
    ingredients do not count."""

    total: NutritionValues
    per_serving: NutritionValues


class RecipeIngredientRead(BaseModel):
    position: int
    ingredient_id: int
    ingredient_name: str
    quantity_g: JsonDecimal
    display_quantity: JsonDecimal | None
    display_unit: str | None
    note: str | None
    group_name: str | None
    optional: bool
    discarded: bool


class StepRead(BaseModel):
    position: int
    instruction: str
    stage_label: str | None
    condition_label: str | None


class RecipeNoteRead(BaseModel):
    position: int
    type: NoteType
    related_to: str | None
    content: str
    created_at: datetime


class NutritionPreview(BaseModel):
    """Nutrition of a recipe that is not saved, as ``RecipeDetail.nutrition`` would give it."""

    quantities_g: list[JsonDecimal] = Field(
        description="Grams of each ingredient line, in order, as they would be saved."
    )
    nutrition: RecipeNutritionRead


class RecipeSummary(BaseModel):
    id: int = Field(description="Stable id; never reused, so it can number recipes.")
    slug: str
    title: str
    description: str
    category: RecipeCategory
    role: RecipeRole | None
    servings: int
    prep_min: int
    cook_min: int
    fridge_days: int | None
    freezer_days: int | None
    image_url: str | None
    status: RecipeStatus
    tags: list[str]
    created_at: datetime
    updated_at: datetime


class RecipeDetail(RecipeSummary):
    source_url: str | None
    ingredients: list[RecipeIngredientRead]
    steps: list[StepRead]
    notes: list[RecipeNoteRead]
    nutrition: RecipeNutritionRead
