"""Convert a recipe amount to grams. Pure: no database, no I/O.

The ingredient's own unit conversions come first (a garlic "diente", a "pieza", or even a
"cucharada" that weighs something unusual). Mass units then convert directly, and volume units,
including the common kitchen measures (cucharada = 15 ml, cucharadita = 5 ml, taza = 240 ml, with
their usual Spanish abbreviations), go through the ingredient's density. A "pizca" is a fixed
0.5 g.
"""

from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal

_MASS_UNITS = {"g": Decimal(1), "kg": Decimal(1000)}
_VOLUME_UNITS_ML = {"ml": Decimal(1), "l": Decimal(1000)}
_CENTIGRAM = Decimal("0.01")

# Kitchen measures in millilitres, by every spelling people use for them in Spanish.
_MEASURE_ML = {
    **dict.fromkeys(
        ("cucharada", "cucharadas", "cda", "cdas", "cda.", "cdas.", "tbsp"), Decimal(15)
    ),
    **dict.fromkeys(
        (
            "cucharadita",
            "cucharaditas",
            "cdta",
            "cdtas",
            "cdita",
            "cditas",
            "cdta.",
            "cdtas.",
            "cdita.",
            "cditas.",
            "tsp",
        ),
        Decimal(5),
    ),
    **dict.fromkeys(("taza", "tazas", "tz", "tz."), Decimal(240)),
}
# A pinch weighs the same whatever the ingredient.
_PINCH_G = Decimal("0.5")
_PINCH_UNITS = frozenset({"pizca", "pizcas"})


class UnitConversionError(ValueError):
    """The amount cannot be converted to grams with the data available."""


def to_grams(
    quantity: Decimal,
    unit: str,
    *,
    conversions: Mapping[str, Decimal],
    density_g_per_ml: Decimal | None,
) -> Decimal:
    """Grams in ``quantity`` ``unit`` of an ingredient, rounded to 0.01 g.

    ``conversions`` maps a unit name (``"diente"``) to the grams in one unit; unit names are
    compared ignoring case and surrounding spaces.
    """
    if quantity <= 0:
        raise UnitConversionError(f"quantity must be positive, got {quantity}")

    key = unit.strip().lower()
    own = {name.strip().lower(): grams for name, grams in conversions.items()}
    if key in own:
        grams = quantity * own[key]
    elif key in _MASS_UNITS:
        grams = quantity * _MASS_UNITS[key]
    elif key in _PINCH_UNITS:
        grams = quantity * _PINCH_G
    elif key in _VOLUME_UNITS_ML or key in _MEASURE_ML:
        if density_g_per_ml is None:
            raise UnitConversionError(f"cannot convert {unit!r} to grams without a density")
        millilitres = _VOLUME_UNITS_ML.get(key) or _MEASURE_ML[key]
        grams = quantity * millilitres * density_g_per_ml
    else:
        raise UnitConversionError(f"no conversion to grams for unit {unit!r}")

    return grams.quantize(_CENTIGRAM, rounding=ROUND_HALF_UP)
