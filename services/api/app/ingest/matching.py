"""Match the ingredient lines of a draft with the catalog and convert them to grams.

Matching ignores case and accents and compares the name and every alias of the catalog's
ingredients with the name as the source wrote it (plural forms are tried too).
"""

import re
from collections.abc import Sequence
from decimal import Decimal

from app.models import Ingredient
from app.schemas.ingest import (
    DraftIngredient,
    EstimatedNutrition,
    LineStatus,
    ProposedIngredient,
    to_decimal,
)
from app.slugs import strip_accents
from app.units import UnitConversionError, to_grams


def normalize(name: str) -> str:
    """``" Ajo  Morado "`` → ``"ajo morado"``; ``"Piña"`` → ``"pina"``."""
    return re.sub(r"\s+", " ", strip_accents(name).lower()).strip()


def _singular(name: str) -> str:
    """A cheap Spanish singular, used on both sides of a comparison so only equality matters."""
    if len(name) > 4 and name.endswith("es"):
        return name[:-2]
    if len(name) > 3 and name.endswith("s"):
        return name[:-1]
    return name


class Catalog:
    """The catalog's ingredients indexed by normalized name and alias."""

    def __init__(self, ingredients: Sequence[Ingredient]) -> None:
        self._exact: dict[str, Ingredient] = {}
        self._loose: dict[str, Ingredient] = {}
        # Names first, so an alias never shadows another ingredient's own name.
        for ingredient in ingredients:
            self._index(normalize(ingredient.name), ingredient)
        for ingredient in ingredients:
            for alias in ingredient.aliases:
                self._index(normalize(alias), ingredient)

    def _index(self, key: str, ingredient: Ingredient) -> None:
        if key:
            self._exact.setdefault(key, ingredient)
            self._loose.setdefault(_singular(key), ingredient)

    def find(self, *names: str) -> Ingredient | None:
        """The ingredient for the first of ``names`` that matches (the canonical name goes
        first, then the text as the source wrote it)."""
        for name in names:
            key = normalize(name)
            found = self._exact.get(key) or self._loose.get(_singular(key))
            if found is not None:
                return found
        return None


# Units that say "no amount": the ingredient is there, but nobody can weigh it.
_NO_AMOUNT_UNITS = frozenset({"al gusto", "c/n", "cantidad necesaria", "cn"})
# Grams given to a line without an amount, so it can be saved. It is optional, so the recipe's
# nutrition ignores it.
SYMBOLIC_GRAMS = Decimal(1)


def match_line(catalog: Catalog, line: DraftIngredient) -> ProposedIngredient:
    quantity = to_decimal(line.quantity) if line.quantity is not None else None
    unit = line.unit.strip() if line.unit else None
    no_amount = quantity is None or (unit is not None and unit.lower() in _NO_AMOUNT_UNITS)
    if no_amount:
        quantity, unit = None, None
    base = {
        "name": line.name,
        "canonical_name": line.canonical_name,
        "search_name_en": line.search_name_en,
        "quantity": quantity,
        "unit": unit,
        "note": line.note,
        "group_name": line.group_name,
        # "Al gusto" is never counted: optional, with a symbolic weight.
        "optional": line.optional or no_amount,
    }
    ingredient = catalog.find(line.canonical_name, line.name)
    if ingredient is None:
        estimate = None
        if line.estimated_nutrition is not None:
            values = line.estimated_nutrition.model_dump()
            estimate = EstimatedNutrition(**{key: to_decimal(v) for key, v in values.items()})
        return ProposedIngredient(
            **base,
            status=LineStatus.UNMATCHED,
            ingredient_id=None,
            ingredient_name=None,
            quantity_g=SYMBOLIC_GRAMS if no_amount else None,
            issue="Not in the catalog",
            estimated_nutrition=estimate,
        )

    matched = {"ingredient_id": ingredient.id, "ingredient_name": ingredient.name}
    if no_amount or quantity is None:
        return ProposedIngredient(
            **base,
            **matched,
            status=LineStatus.MATCHED,
            quantity_g=SYMBOLIC_GRAMS,
            issue=None,
            estimated_nutrition=None,
        )
    grams, issue = _grams(ingredient, quantity, unit)
    return ProposedIngredient(
        **base,
        **matched,
        status=LineStatus.MATCHED if grams is not None else LineStatus.UNIT_MISSING,
        quantity_g=grams,
        issue=issue,
        estimated_nutrition=None,
    )


def _grams(
    ingredient: Ingredient, quantity: Decimal, unit: str | None
) -> tuple[Decimal | None, str | None]:
    if unit is None:
        # A bare count ("2 huevos"): only the ingredient's own conversions can say how much.
        unit = "pieza"
    try:
        grams = to_grams(
            quantity,
            unit,
            conversions={c.unit: c.grams for c in ingredient.unit_conversions},
            density_g_per_ml=ingredient.density_g_per_ml,
        )
    except UnitConversionError as error:
        return None, str(error)
    return grams, None
