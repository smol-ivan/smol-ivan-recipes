from pydantic import BaseModel, Field

from app.schemas.common import JsonDecimal


class UsdaFood(BaseModel):
    """A USDA FoodData Central food with the nutrients we store, per 100 g.

    A nutrient USDA does not report for the food is null, never 0.
    """

    fdc_id: int = Field(description="FoodData Central id: the ingredient's source_id.")
    description: str
    data_type: str = Field(description='"Foundation" or "SR Legacy".')
    kcal: JsonDecimal | None
    protein_g: JsonDecimal | None
    carbs_g: JsonDecimal | None
    fat_g: JsonDecimal | None
    fiber_g: JsonDecimal | None
    sugar_g: JsonDecimal | None
    sodium_mg: JsonDecimal | None


class UsdaSearchResponse(BaseModel):
    query: str
    foods: list[UsdaFood]
