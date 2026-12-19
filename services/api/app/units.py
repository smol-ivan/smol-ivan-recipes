"""Convert a recipe amount to grams. Pure: no database, no I/O.

The ingredient's own unit conversions come first (a garlic "diente", a "pieza", or even a
"cucharada" that weighs something unusual). Mass units then convert directly, and volume units,
including the common kitchen measures (cucharada = 15 ml, cucharadita = 5 ml, taza = 240 ml, with
their usual Spanish abbreviations), go through the ingredient's density. A "pizca" is a fixed
0.5 g. An own conversion named "taza" also serves "tazas", "tz"...
"""

from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal

_MASS_UNITS = {"g": Decimal(1), "kg": Decimal(1000)}
_VOLUME_UNITS_ML = {"ml": Decimal(1), "l": Decimal(1000)}
_CENTIGRAM = Decimal("0.01")

# Kitchen measures in millilitres, and every spelling people use for them in Spanish.
_MEASURE_ML = {"cucharada": Decimal(15), "cucharadita": Decimal(5), "taza": Decimal(240)}
_SPELLINGS = {
    "cucharada": ("cucharadas", "cda", "cdas", "cda.", "cdas.", "tbsp"),
    "cucharadita": (
        *("cucharaditas", "cdta", "cdtas", "cdita", "cditas", "tsp"),
        *("cdta.", "cdtas.", "cdita.", "cditas."),
    ),
    "taza": ("tazas", "tz", "tz."),
    # A pinch weighs the same whatever the ingredient.
    "pizca": ("pizcas",),
}
_CANONICAL = {alias: name for name, aliases in _SPELLINGS.items() for alias in aliases}
_PINCH_G = Decimal("0.5")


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
    key = _CANONICAL.get(key, key)
    # The ingredient's own conversions win, under any spelling of the measure.
    own = {}
    for name, per_unit in conversions.items():
        name = name.strip().lower()
        own[_CANONICAL.get(name, name)] = per_unit
    if key in own:
        grams = quantity * own[key]
    elif key in _MASS_UNITS:
        grams = quantity * _MASS_UNITS[key]
    elif key == "pizca":
        grams = quantity * _PINCH_G
    elif key in _VOLUME_UNITS_ML or key in _MEASURE_ML:
        if density_g_per_ml is None:
            raise UnitConversionError(f"cannot convert {unit!r} to grams without a density")
        millilitres = _VOLUME_UNITS_ML.get(key) or _MEASURE_ML[key]
        grams = quantity * millilitres * density_g_per_ml
    else:
        raise UnitConversionError(f"no conversion to grams for unit {unit!r}")

    return grams.quantize(_CENTIGRAM, rounding=ROUND_HALF_UP)
