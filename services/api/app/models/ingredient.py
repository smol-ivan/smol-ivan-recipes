from __future__ import annotations

from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.enums import IngredientSource, check_in

# Nutrient columns, all per 100 g of the ingredient.
NUTRIENT_COLUMNS = ("kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "sodium_mg")


def _nutrient() -> Mapped[Decimal]:
    return mapped_column(Numeric(8, 2))


class Ingredient(Base):
    __tablename__ = "ingredients"
    __table_args__ = (
        *(
            CheckConstraint(f"{column} >= 0", name=f"{column}_non_negative")
            for column in NUTRIENT_COLUMNS
        ),
        CheckConstraint("density_g_per_ml > 0", name="density_positive"),
        CheckConstraint(check_in("source", IngredientSource), name="source"),
        Index("ix_ingredients_source_source_id", "source", "source_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
    aliases: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    category: Mapped[str] = mapped_column(Text)

    kcal: Mapped[Decimal] = _nutrient()
    protein_g: Mapped[Decimal] = _nutrient()
    carbs_g: Mapped[Decimal] = _nutrient()
    fat_g: Mapped[Decimal] = _nutrient()
    fiber_g: Mapped[Decimal] = _nutrient()
    sugar_g: Mapped[Decimal] = _nutrient()
    sodium_mg: Mapped[Decimal] = _nutrient()

    density_g_per_ml: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))
    source: Mapped[str] = mapped_column(Text)
    source_id: Mapped[str | None] = mapped_column(Text)

    unit_conversions: Mapped[list[UnitConversion]] = relationship(
        back_populates="ingredient",
        cascade="all, delete-orphan",
        order_by="UnitConversion.unit",
        lazy="selectin",
    )


class UnitConversion(Base):
    """Weight of one unit of an ingredient, such as one garlic clove ("diente") in grams."""

    __tablename__ = "unit_conversions"
    __table_args__ = (
        UniqueConstraint("ingredient_id", "unit"),
        CheckConstraint("grams > 0", name="grams_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ingredient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ingredients.id", ondelete="CASCADE")
    )
    unit: Mapped[str] = mapped_column(Text)
    grams: Mapped[Decimal] = mapped_column(Numeric(8, 2))

    ingredient: Mapped[Ingredient] = relationship(back_populates="unit_conversions")
