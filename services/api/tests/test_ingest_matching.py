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
    line = match_line(Catalog([egg]), DraftIngredient(name="huevos", quantity=2))
    assert line.status == LineStatus.MATCHED
    assert line.quantity_g == Decimal(100)


def test_line_with_a_volume_and_a_density() -> None:
    oil = ingredient("aceite", density_g_per_ml=Decimal("0.92"))
    line = match_line(Catalog([oil]), DraftIngredient(name="aceite", quantity=100, unit="ml"))
    assert line.quantity_g == Decimal("92.00")
