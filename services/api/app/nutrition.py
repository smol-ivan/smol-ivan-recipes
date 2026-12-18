"""Recipe nutrition, computed from ingredient quantities. Pure: no database, no I/O.

Nutrition is never stored (decision D7). A recipe's totals are the sum, over the ingredients that
are eaten, of ``quantity_g / 100 * nutrients_per_100g``; per-serving values divide the total by
the number of servings. Optional ingredients (may be left out) and discarded ones (strained or
thrown away, such as the kombu of a broth) do not count.

All arithmetic is done in ``Decimal`` and rounding happens once, at the end: per-serving values
are derived from the unrounded total, so rounding errors do not compound.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, fields
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal(0)
HUNDRED = Decimal(100)

# Energy and sodium are shown as whole numbers; grams of macronutrients with one decimal.
_WHOLE = Decimal(1)
_ONE_DECIMAL = Decimal("0.1")


@dataclass(frozen=True, slots=True)
class Nutrients:
    """An amount of the tracked nutrients: per 100 g of an ingredient, or for a whole recipe."""

    kcal: Decimal = ZERO
    protein_g: Decimal = ZERO
    carbs_g: Decimal = ZERO
    fat_g: Decimal = ZERO
    fiber_g: Decimal = ZERO
    sugar_g: Decimal = ZERO
    sodium_mg: Decimal = ZERO

    def __add__(self, other: Nutrients) -> Nutrients:
        return Nutrients(
            **{f.name: getattr(self, f.name) + getattr(other, f.name) for f in fields(self)}
        )

    def scale(self, factor: Decimal) -> Nutrients:
        return Nutrients(**{f.name: getattr(self, f.name) * factor for f in fields(self)})

    def divide(self, divisor: Decimal) -> Nutrients:
        return Nutrients(**{f.name: getattr(self, f.name) / divisor for f in fields(self)})

    def rounded(self) -> Nutrients:
        """Round for display: kcal and sodium to whole numbers, grams to one decimal."""
        return Nutrients(
            **{
                f.name: _round(
                    getattr(self, f.name),
                    _WHOLE if f.name in ("kcal", "sodium_mg") else _ONE_DECIMAL,
                )
                for f in fields(self)
            }
        )


@dataclass(frozen=True, slots=True)
class IngredientLine:
    """One ingredient of a recipe, as far as nutrition is concerned."""

    quantity_g: Decimal
    per_100g: Nutrients
    optional: bool = False
    discarded: bool = False

    @property
    def eaten(self) -> bool:
        return not (self.optional or self.discarded)


@dataclass(frozen=True, slots=True)
class RecipeNutrition:
    total: Nutrients
    per_serving: Nutrients


def calculate(lines: Iterable[IngredientLine], servings: int) -> RecipeNutrition:
    """Total and per-serving nutrition, rounded. Optional and discarded ingredients do not
    count."""
    if servings <= 0:
        raise ValueError(f"servings must be positive, got {servings}")

    total = Nutrients()
    for line in lines:
        if not line.eaten:
            continue
        total += line.per_100g.scale(line.quantity_g / HUNDRED)

    return RecipeNutrition(
        total=total.rounded(),
        per_serving=total.divide(Decimal(servings)).rounded(),
    )


def _round(value: Decimal, step: Decimal) -> Decimal:
    rounded = value.quantize(step, rounding=ROUND_HALF_UP)
    # Avoid "-0" and normalise 0.0 / 0 so equal values compare and print the same.
    return rounded if rounded != ZERO else ZERO.quantize(step)
