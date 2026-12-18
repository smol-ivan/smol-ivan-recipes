"""Convert a recipe amount to grams. Pure: no database, no I/O.

Mass units convert directly, volume units go through the ingredient's density, and anything
else (a garlic "diente", a "pieza") is looked up in the ingredient's unit conversions.
"""

from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal

_MASS_UNITS = {"g": Decimal(1), "kg": Decimal(1000)}
_VOLUME_UNITS_ML = {"ml": Decimal(1), "l": Decimal(1000)}
_CENTIGRAM = Decimal("0.01")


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
    if key in _MASS_UNITS:
        grams = quantity * _MASS_UNITS[key]
    elif key in _VOLUME_UNITS_ML:
        if density_g_per_ml is None:
            raise UnitConversionError(f"cannot convert {unit!r} to grams without a density")
        grams = quantity * _VOLUME_UNITS_ML[key] * density_g_per_ml
    else:
        per_unit = {name.strip().lower(): grams for name, grams in conversions.items()}
        if key not in per_unit:
            raise UnitConversionError(f"no conversion to grams for unit {unit!r}")
        grams = quantity * per_unit[key]

    return grams.quantize(_CENTIGRAM, rounding=ROUND_HALF_UP)
