"""Database access for the API routers. Routers map the errors raised here to HTTP responses."""


class ConflictError(Exception):
    """A unique value (recipe slug, ingredient name) is already taken."""


class InvalidReferenceError(Exception):
    """The request points to rows that do not exist, such as an unknown ingredient id."""


class UnitConversionFailed(Exception):
    """An ingredient line gives an amount in a unit that cannot be converted to grams."""

    def __init__(
        self, *, index: int, ingredient_id: int, ingredient_name: str, unit: str, reason: str
    ) -> None:
        self.index = index
        self.ingredient_id = ingredient_id
        self.ingredient_name = ingredient_name
        self.unit = unit
        super().__init__(
            f"Ingredient {ingredient_name!r} (id {ingredient_id}, line {index + 1}): {reason}. "
            "Add the unit to the ingredient's unit_conversions (or a density, for ml and l), "
            "or send quantity_g."
        )
