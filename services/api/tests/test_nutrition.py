"""Unit tests for the pure nutrition calculation (no database)."""

from decimal import Decimal

import pytest

from app.nutrition import IngredientLine, Nutrients, calculate

D = Decimal

# Per 100 g, rounded figures that make the expected results easy to check by hand.
RICE = Nutrients(
    kcal=D(360),
    protein_g=D(7),
    carbs_g=D(80),
    fat_g=D("0.5"),
    fiber_g=D(1),
    sugar_g=D(0),
    sodium_mg=D(5),
)
OIL = Nutrients(kcal=D(884), fat_g=D(100))
SALT = Nutrients(sodium_mg=D(38758))


def test_single_ingredient_scales_by_quantity() -> None:
    result = calculate([IngredientLine(quantity_g=D(200), per_100g=RICE)], servings=1)

    assert result.total == Nutrients(
        kcal=D(720),
        protein_g=D("14.0"),
        carbs_g=D("160.0"),
        fat_g=D("1.0"),
        fiber_g=D("2.0"),
        sugar_g=D("0.0"),
        sodium_mg=D(10),
    )
    assert result.per_serving == result.total


def test_ingredients_are_summed() -> None:
    lines = [
        IngredientLine(quantity_g=D(100), per_100g=RICE),
        IngredientLine(quantity_g=D(10), per_100g=OIL),
        IngredientLine(quantity_g=D(2), per_100g=SALT),
    ]

    total = calculate(lines, servings=1).total

    assert total.kcal == D(360 + 88)  # 884 * 0.1 = 88.4 -> 448.4 -> 448
    assert total.fat_g == D("10.5")  # 0.5 + 10
    assert total.sodium_mg == D(780)  # 5 + 775.16 = 780.16 -> 780


def test_optional_ingredients_do_not_count() -> None:
    lines = [
        IngredientLine(quantity_g=D(100), per_100g=RICE),
        IngredientLine(quantity_g=D(15), per_100g=OIL, optional=True),
    ]

    result = calculate(lines, servings=1)

    assert result.total == calculate([lines[0]], servings=1).total


def test_only_optional_ingredients_gives_zero() -> None:
    lines = [IngredientLine(quantity_g=D(50), per_100g=OIL, optional=True)]

    assert calculate(lines, servings=2).total == Nutrients().rounded()


def test_per_serving_divides_the_total() -> None:
    result = calculate([IngredientLine(quantity_g=D(400), per_100g=RICE)], servings=4)

    assert result.total.kcal == D(1440)
    assert result.per_serving.kcal == D(360)
    assert result.per_serving.protein_g == D("7.0")


def test_per_serving_is_derived_from_the_unrounded_total() -> None:
    # Total fat 0.25 g rounds to 0.3; per serving 0.125 rounds to 0.1, not 0.3 / 2 = 0.15 -> 0.2.
    fat = Nutrients(fat_g=D(1))
    result = calculate([IngredientLine(quantity_g=D(25), per_100g=fat)], servings=2)

    assert result.total.fat_g == D("0.3")
    assert result.per_serving.fat_g == D("0.1")


def test_rounding_is_half_up() -> None:
    # 2.5 kcal rounds up to 3 (banker's rounding would give 2); 0.05 g rounds up to 0.1.
    per_100g = Nutrients(kcal=D(250), protein_g=D(5), sodium_mg=D("50"))
    result = calculate([IngredientLine(quantity_g=D(1), per_100g=per_100g)], servings=1)

    assert result.total.kcal == D(3)
    assert result.total.protein_g == D("0.1")
    assert result.total.sodium_mg == D(1)  # 0.5 -> 1


def test_rounding_precision_per_nutrient() -> None:
    per_100g = Nutrients(kcal=D("123.456"), protein_g=D("12.345"), sodium_mg=D("67.89"))
    result = calculate([IngredientLine(quantity_g=D(100), per_100g=per_100g)], servings=1)

    assert str(result.total.kcal) == "123"
    assert str(result.total.protein_g) == "12.3"
    assert str(result.total.sodium_mg) == "68"


def test_servings_that_do_not_divide_evenly() -> None:
    result = calculate([IngredientLine(quantity_g=D(100), per_100g=RICE)], servings=3)

    assert result.per_serving.kcal == D(120)
    assert result.per_serving.protein_g == D("2.3")  # 7 / 3 = 2.333...
    assert result.per_serving.fat_g == D("0.2")  # 0.5 / 3 = 0.1666...


def test_recipe_without_ingredients() -> None:
    result = calculate([], servings=2)

    assert result.total == Nutrients().rounded()
    assert result.per_serving == Nutrients().rounded()


@pytest.mark.parametrize("servings", [0, -1])
def test_servings_must_be_positive(servings: int) -> None:
    with pytest.raises(ValueError, match="servings must be positive"):
        calculate([IngredientLine(quantity_g=D(100), per_100g=RICE)], servings=servings)


def test_discarded_ingredients_do_not_count() -> None:
    # Like the kombu of a broth: listed in the recipe, strained out before eating.
    lines = [
        IngredientLine(quantity_g=D(100), per_100g=RICE),
        IngredientLine(quantity_g=D(10), per_100g=OIL, discarded=True),
    ]

    result = calculate(lines, servings=2)

    assert result.total == calculate([lines[0]], servings=2).total
    assert result.per_serving.kcal == D(180)


def test_optional_and_discarded_together_do_not_count() -> None:
    lines = [
        IngredientLine(quantity_g=D(100), per_100g=RICE),
        IngredientLine(quantity_g=D(10), per_100g=OIL, optional=True, discarded=True),
        IngredientLine(quantity_g=D(2), per_100g=SALT, discarded=True),
    ]

    total = calculate(lines, servings=1).total

    assert total.kcal == D(360)
    assert total.sodium_mg == D(5)  # only the rice's own sodium


def test_only_discarded_ingredients_gives_zero() -> None:
    lines = [IngredientLine(quantity_g=D(2000), per_100g=SALT, discarded=True)]

    assert calculate(lines, servings=2).per_serving == Nutrients().rounded()


@pytest.mark.parametrize(
    ("optional", "discarded", "eaten"),
    [(False, False, True), (True, False, False), (False, True, False), (True, True, False)],
)
def test_eaten_flag(optional: bool, discarded: bool, eaten: bool) -> None:
    line = IngredientLine(quantity_g=D(1), per_100g=RICE, optional=optional, discarded=discarded)

    assert line.eaten is eaten
