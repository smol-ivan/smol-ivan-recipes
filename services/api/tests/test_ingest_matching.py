from decimal import Decimal

from app.ingest.matching import Catalog, match_line, normalize
from app.models import Ingredient, UnitConversion
from app.schemas.ingest import DraftIngredient, LineStatus


def ingredient(name: str, aliases: list[str] | None = None, **kwargs: object) -> Ingredient:
    return Ingredient(
        id=kwargs.pop("id", 1),
        name=name,
        aliases=aliases or [],
        unit_conversions=kwargs.pop("unit_conversions", []),
        density_g_per_ml=kwargs.pop("density_g_per_ml", None),
    )


def test_normalize() -> None:
    assert normalize("  Piña   COLADA ") == "pina colada"


def test_find_by_name_alias_accents_and_plural() -> None:
    catalog = Catalog(
        [
            ingredient("jitomate", ["tomate rojo"], id=1),
            ingredient("piña", id=2),
            ingredient("cebolla", id=3),
        ]
    )
    assert catalog.find("JITOMATE").id == 1  # type: ignore[union-attr]
    assert catalog.find("Tomate  rojo").id == 1  # type: ignore[union-attr]
    assert catalog.find("pina").id == 2  # type: ignore[union-attr]
    assert catalog.find("cebollas").id == 3  # type: ignore[union-attr]
    assert catalog.find("pimiento") is None
    assert catalog.find("") is None


def test_a_name_wins_over_another_ingredients_alias() -> None:
    catalog = Catalog([ingredient("ajo en polvo", ["ajo"], id=1), ingredient("ajo", id=2)])
    assert catalog.find("ajo").id == 2  # type: ignore[union-attr]


def test_line_without_unit_uses_the_piece_conversion() -> None:
    egg = ingredient("huevo", unit_conversions=[UnitConversion(unit="pieza", grams=Decimal(50))])
    line = match_line(
        Catalog([egg]), DraftIngredient(name="huevos", canonical_name="huevo", quantity=2)
    )
    assert line.status == LineStatus.MATCHED
    assert line.quantity_g == Decimal(100)


def test_line_with_a_volume_and_a_density() -> None:
    oil = ingredient("aceite", density_g_per_ml=Decimal("0.92"))
    line = match_line(
        Catalog([oil]),
        DraftIngredient(name="aceite", canonical_name="aceite", quantity=100, unit="ml"),
    )
    assert line.quantity_g == Decimal("92.00")


def test_canonical_name_is_tried_before_the_text_as_written() -> None:
    catalog = Catalog([ingredient("salmón", id=1), ingredient("lomos de salmón", id=2)])
    line = DraftIngredient(name="lomos de salmón", canonical_name="salmón", quantity=1, unit="g")
    assert match_line(catalog, line).ingredient_id == 1
    # Not found by the canonical name: the original text still matches.
    other = DraftIngredient(name="lomos de salmón", canonical_name="pescado", quantity=1, unit="g")
    assert match_line(catalog, other).ingredient_id == 2


def test_a_line_without_amount_is_optional_with_a_symbolic_gram() -> None:
    catalog = Catalog([ingredient("sal", id=1)])
    for unit in (None, "al gusto", "C/N"):
        line = match_line(catalog, DraftIngredient(name="sal", canonical_name="sal", unit=unit))
        assert (line.status, line.optional, line.quantity_g) == (
            LineStatus.MATCHED,
            True,
            Decimal(1),
        )
        assert line.quantity is None
        assert line.unit is None


def test_measures_need_a_density_or_stay_unit_missing() -> None:
    flour = ingredient("harina", unit_conversions=[UnitConversion(unit="taza", grams=Decimal(120))])
    honey = ingredient("miel", id=2)
    catalog = Catalog([flour, honey])
    cup = DraftIngredient(name="harina", canonical_name="harina", quantity=2, unit="tz")
    assert match_line(catalog, cup).quantity_g == Decimal(240)
    spoon = DraftIngredient(name="miel", canonical_name="miel", quantity=1, unit="cda")
    result = match_line(catalog, spoon)
    assert result.status == LineStatus.UNIT_MISSING
    assert "density" in (result.issue or "")
