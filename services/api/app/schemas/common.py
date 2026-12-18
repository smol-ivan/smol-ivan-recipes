from decimal import Decimal
from typing import Annotated

from pydantic import Field, PlainSerializer, WithJsonSchema

# A decimal amount (nutrients, grams, quantities). Kept as Decimal inside the API so sums and
# rounding are exact, but always written to JSON as a number: Pydantic would otherwise
# serialise Decimal as a string.
JsonDecimal = Annotated[
    Decimal,
    PlainSerializer(float, return_type=float, when_used="json"),
    WithJsonSchema({"type": "number"}),
]

NonNegativeDecimal = Annotated[JsonDecimal, Field(ge=0, max_digits=8, decimal_places=2)]
PositiveQuantity = Annotated[JsonDecimal, Field(gt=0, max_digits=10, decimal_places=2)]

NonEmptyStr = Annotated[str, Field(min_length=1, max_length=500)]
