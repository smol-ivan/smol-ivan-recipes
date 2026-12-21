"""Closed sets of values shared by the ORM models and the API schemas.

They are stored as ``text`` columns guarded by a CHECK constraint rather than native Postgres
enums, so adding a value later is a one-line migration.
"""

from enum import StrEnum


class IngredientSource(StrEnum):
    USDA = "usda"
    OFF = "off"
    MANUAL = "manual"
    # Nutrients estimated by the model during ingestion and accepted, still to be checked.
    AI = "ai"


class RecipeCategory(StrEnum):
    COMIDA = "comida"
    CREMA_SOPA = "crema_sopa"
    GUARNICION = "guarnicion"
    SALSA = "salsa"
    POSTRE = "postre"
    BEBIDA = "bebida"
    SNACK = "snack"
    BASICOS = "basicos"


class RecipeRole(StrEnum):
    COMPLETE = "complete"
    PROTEIN = "protein"
    BASE = "base"
    SIDE = "side"
    SAUCE = "sauce"


class RecipeStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"


class NoteType(StrEnum):
    SUBSTITUTION = "substitution"
    TECHNIQUE = "technique"
    EQUIPMENT = "equipment"
    NOTE = "note"


def check_in(column: str, values: type[StrEnum]) -> str:
    """SQL for a CHECK constraint that limits ``column`` to the values of ``values``."""
    allowed = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({allowed})"


class IngestStatus(StrEnum):
    OK = "ok"
    INVALID_RESPONSE = "invalid_response"
    BEDROCK_ERROR = "bedrock_error"
    TIMEOUT = "timeout"
    BAD_INPUT = "bad_input"
