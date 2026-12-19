"""Unit tests for the pure grams conversion (no database)."""

from decimal import Decimal

import pytest

from app.units import UnitConversionError, to_grams

D = Decimal
GARLIC = {"diente": D(3), "cabeza": D(40)}


def test_grams_pass_through() -> None:
    assert to_grams(D(15), "g", conversions={}, density_g_per_ml=None) == D("15.00")


def test_kilograms() -> None:
    assert to_grams(D("1.5"), "kg", conversions={}, density_g_per_ml=None) == D(1500)


def test_millilitres_use_density() -> None:
    assert to_grams(D(15), "ml", conversions={}, density_g_per_ml=D("0.92")) == D("13.80")


def test_litres_use_density() -> None:
    assert to_grams(D(1), "l", conversions={}, density_g_per_ml=D(1)) == D(1000)


def test_volume_without_density_fails() -> None:
    with pytest.raises(UnitConversionError, match="density"):
        to_grams(D(15), "ml", conversions={}, density_g_per_ml=None)


def test_named_unit_uses_conversion_table() -> None:
    assert to_grams(D(2), "diente", conversions=GARLIC, density_g_per_ml=None) == D(6)


def test_unit_names_ignore_case_and_spaces() -> None:
    assert to_grams(D(1), " Cabeza ", conversions=GARLIC, density_g_per_ml=None) == D(40)
    assert to_grams(D(250), "ML", conversions={}, density_g_per_ml=D(1)) == D(250)


def test_unknown_unit_fails() -> None:
    with pytest.raises(UnitConversionError, match="tallo"):
        to_grams(D(1), "tallo", conversions=GARLIC, density_g_per_ml=None)


def test_result_is_rounded_to_centigrams() -> None:
    # 45 ml * 1.082 g/ml = 48.69 g; 1 ml * 0.9135 = 0.9135 -> 0.91
    assert to_grams(D(45), "ml", conversions={}, density_g_per_ml=D("1.082")) == D("48.69")
    assert to_grams(D(1), "ml", conversions={}, density_g_per_ml=D("0.9135")) == D("0.91")


@pytest.mark.parametrize("quantity", [D(0), D(-1)])
def test_quantity_must_be_positive(quantity: Decimal) -> None:
    with pytest.raises(UnitConversionError, match="positive"):
        to_grams(quantity, "g", conversions={}, density_g_per_ml=None)


OIL = D("0.92")


@pytest.mark.parametrize(
    ("unit", "ml"),
    [
        *[(u, 15) for u in ("cucharada", "Cucharadas", "cda", "cdas", "cda.", "tbsp")],
        *[(u, 5) for u in ("cucharadita", "cucharaditas", "cdta", "cdita", "cditas", "tsp")],
        *[(u, 240) for u in ("taza", "tazas", "tz", " TZ ")],
    ],
)
def test_kitchen_measures_use_the_density(unit: str, ml: int) -> None:
    grams = to_grams(D(2), unit, conversions={}, density_g_per_ml=OIL)
    assert grams == (D(2) * ml * OIL).quantize(D("0.01"))


def test_kitchen_measure_without_density_fails() -> None:
    for unit in ("cucharada", "cdta", "taza"):
        with pytest.raises(UnitConversionError, match="density"):
            to_grams(D(1), unit, conversions={}, density_g_per_ml=None)


def test_fractional_measures() -> None:
    assert to_grams(D("0.5"), "taza", conversions={}, density_g_per_ml=D(1)) == D(120)


def test_a_pinch_is_half_a_gram_with_or_without_density() -> None:
    assert to_grams(D(1), "pizca", conversions={}, density_g_per_ml=None) == D("0.50")
    assert to_grams(D(3), "pizcas", conversions={}, density_g_per_ml=OIL) == D("1.50")


def test_the_ingredients_own_conversion_wins() -> None:
    # Flour: a cup weighs 120 g, whatever the density says.
    assert to_grams(D(1), "taza", conversions={"taza": D(120)}, density_g_per_ml=D(1)) == D(120)
    # And it works without a density.
    assert to_grams(D(2), "Cucharada", conversions={"cucharada": D(8)}, density_g_per_ml=None) == D(
        16
    )
    assert to_grams(D(1), "pizca", conversions={"pizca": D(1)}, density_g_per_ml=None) == D(1)


def test_the_own_conversion_serves_every_spelling_of_the_measure() -> None:
    for unit in ("taza", "tazas", "TZ", "tz."):
        assert to_grams(D(1), unit, conversions={"Taza": D(120)}, density_g_per_ml=None) == D(120)
