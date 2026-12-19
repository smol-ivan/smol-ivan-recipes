from typing import Annotated, ClassVar, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import IngredientSource
from app.schemas.common import JsonDecimal, NonEmptyStr, NonNegativeDecimal

Density = Annotated[JsonDecimal, Field(gt=0, max_digits=6, decimal_places=3)]
Grams = Annotated[JsonDecimal, Field(gt=0, max_digits=8, decimal_places=2)]


class UnitConversionIn(BaseModel):
    unit: NonEmptyStr = Field(description='Unit name, for example "diente" or "pieza".')
    grams: Grams = Field(description="Grams in one unit.")


class UnitConversionRead(UnitConversionIn):
    model_config = ConfigDict(from_attributes=True)


def _check_unique_units(conversions: list[UnitConversionIn] | None) -> None:
    if conversions is None:
        return
    units = [conversion.unit.strip().lower() for conversion in conversions]
    if len(units) != len(set(units)):
        raise ValueError("unit_conversions has the same unit more than once")


class _Nutrients(BaseModel):
    kcal: NonNegativeDecimal = Field(description="Energy per 100 g (kcal).")
    protein_g: NonNegativeDecimal = Field(description="Protein per 100 g (g).")
    carbs_g: NonNegativeDecimal = Field(description="Carbohydrates per 100 g (g).")
    fat_g: NonNegativeDecimal = Field(description="Total fat per 100 g (g).")
    fiber_g: NonNegativeDecimal = Field(description="Dietary fibre per 100 g (g).")
    sugar_g: NonNegativeDecimal = Field(description="Total sugars per 100 g (g).")
    sodium_mg: NonNegativeDecimal = Field(description="Sodium per 100 g (mg).")


class IngredientCreate(_Nutrients):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "ajo",
                    "aliases": ["ajo morado"],
                    "category": "verdura",
                    "kcal": 149,
                    "protein_g": 6.36,
                    "carbs_g": 33.06,
                    "fat_g": 0.5,
                    "fiber_g": 2.1,
                    "sugar_g": 1,
                    "sodium_mg": 17,
                    "density_g_per_ml": None,
                    "source": "usda",
                    "source_id": "169230",
                    "unit_conversions": [{"unit": "diente", "grams": 3}],
                }
            ]
        }
    )

    name: NonEmptyStr = Field(description="Unique name, in Spanish.")
    aliases: list[NonEmptyStr] = Field(default_factory=list, description="Other names.")
    category: NonEmptyStr
    density_g_per_ml: Density | None = Field(
        default=None, description="Density, to convert millilitres to grams."
    )
    source: IngredientSource = Field(description="Where the nutrient values come from.")
    source_id: NonEmptyStr | None = Field(
        default=None, description="Id in the source, such as the USDA FoodData Central fdcId."
    )
    unit_conversions: list[UnitConversionIn] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_units(self) -> Self:
        _check_unique_units(self.unit_conversions)
        return self


class IngredientUpdate(BaseModel):
    """Partial update. ``unit_conversions``, when given, replaces the whole list."""

    name: NonEmptyStr | None = None
    aliases: list[NonEmptyStr] | None = None
    category: NonEmptyStr | None = None
    kcal: NonNegativeDecimal | None = None
    protein_g: NonNegativeDecimal | None = None
    carbs_g: NonNegativeDecimal | None = None
    fat_g: NonNegativeDecimal | None = None
    fiber_g: NonNegativeDecimal | None = None
    sugar_g: NonNegativeDecimal | None = None
    sodium_mg: NonNegativeDecimal | None = None
    density_g_per_ml: Density | None = None
    source: IngredientSource | None = None
    source_id: NonEmptyStr | None = None
    unit_conversions: list[UnitConversionIn] | None = None

    # Fields that may be set to null; the rest are required columns.
    _NULLABLE: ClassVar[frozenset[str]] = frozenset({"density_g_per_ml", "source_id"})

    @model_validator(mode="after")
    def _check(self) -> Self:
        for field in self.model_fields_set - self._NULLABLE:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        _check_unique_units(self.unit_conversions)
        return self


class IngredientRead(_Nutrients):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    aliases: list[str]
    category: str
    density_g_per_ml: JsonDecimal | None
    source: IngredientSource
    source_id: str | None
    unit_conversions: list[UnitConversionRead]


class RecipeRef(BaseModel):
    slug: str
    title: str


class IngredientInUse(BaseModel):
    """Response of ``DELETE /ingredients/{id}`` when recipes still use the ingredient."""

    detail: str
    recipes: list[RecipeRef]
