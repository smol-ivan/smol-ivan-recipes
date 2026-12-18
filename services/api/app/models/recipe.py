from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    Table,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.enums import NoteType, RecipeCategory, RecipeRole, RecipeStatus, check_in
from app.models.ingredient import Ingredient

SLUG_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"

recipe_tags = Table(
    "recipe_tags",
    Base.metadata,
    Column("recipe_id", BigInteger, ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", BigInteger, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
    Index("ix_recipe_tags_tag_id", "tag_id"),
)


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (
        # Tags are unique regardless of case: "Pescado" and "pescado" are the same tag.
        Index("uq_tags_name_lower", func.lower(text("name")), unique=True),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text)


class Recipe(Base):
    __tablename__ = "recipes"
    __table_args__ = (
        CheckConstraint(f"slug ~ '{SLUG_PATTERN}'", name="slug_format"),
        CheckConstraint(check_in("category", RecipeCategory), name="category"),
        CheckConstraint(check_in("role", RecipeRole), name="role"),
        CheckConstraint(check_in("status", RecipeStatus), name="status"),
        CheckConstraint("servings > 0", name="servings_positive"),
        CheckConstraint("prep_min >= 0", name="prep_min_non_negative"),
        CheckConstraint("cook_min >= 0", name="cook_min_non_negative"),
        CheckConstraint("fridge_days >= 0", name="fridge_days_non_negative"),
        CheckConstraint("freezer_days >= 0", name="freezer_days_non_negative"),
    )
    # Fetch server-generated values (timestamps) with RETURNING after INSERT and UPDATE.
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    slug: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    category: Mapped[str] = mapped_column(Text, index=True)
    role: Mapped[str | None] = mapped_column(Text, index=True)
    servings: Mapped[int] = mapped_column(Integer)
    prep_min: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cook_min: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    fridge_days: Mapped[int | None] = mapped_column(Integer)
    freezer_days: Mapped[int | None] = mapped_column(Integer)
    image_url: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        Text, index=True, default=RecipeStatus.DRAFT.value, server_default=RecipeStatus.DRAFT.value
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    ingredients: Mapped[list[RecipeIngredient]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="RecipeIngredient.position",
        lazy="raise",
    )
    steps: Mapped[list[Step]] = relationship(
        cascade="all, delete-orphan", order_by="Step.position", lazy="raise"
    )
    notes: Mapped[list[RecipeNote]] = relationship(
        cascade="all, delete-orphan", order_by="RecipeNote.position", lazy="raise"
    )
    tags: Mapped[list[Tag]] = relationship(
        secondary=recipe_tags, order_by=lambda: func.lower(Tag.name), lazy="raise"
    )


class RecipeIngredient(Base):
    """One line of a recipe's ingredient list.

    ``quantity_g`` is the canonical amount used for nutrition and scaling; ``display_quantity``
    and ``display_unit`` keep the amount as the recipe states it (for example 1 "diente").
    """

    __tablename__ = "recipe_ingredients"
    __table_args__ = (
        UniqueConstraint("recipe_id", "position"),
        CheckConstraint("quantity_g > 0", name="quantity_g_positive"),
        CheckConstraint("position >= 0", name="position_non_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    recipe_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("recipes.id", ondelete="CASCADE"))
    ingredient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ingredients.id", ondelete="RESTRICT"), index=True
    )
    quantity_g: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    display_quantity: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    display_unit: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    group_name: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)
    optional: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Strained or thrown away, not eaten (kombu in a broth, pasta water): listed and bought, but
    # adds no nutrition.
    discarded: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    recipe: Mapped[Recipe] = relationship(back_populates="ingredients")
    ingredient: Mapped[Ingredient] = relationship(lazy="raise")


class Step(Base):
    __tablename__ = "steps"
    __table_args__ = (
        UniqueConstraint("recipe_id", "position"),
        CheckConstraint("position >= 0", name="position_non_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    recipe_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("recipes.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    instruction: Mapped[str] = mapped_column(Text)
    stage_label: Mapped[str | None] = mapped_column(Text)
    condition_label: Mapped[str | None] = mapped_column(Text)


class RecipeNote(Base):
    """A chef's note on a recipe: a substitution, a technique, equipment or a plain note."""

    __tablename__ = "recipe_notes"
    __table_args__ = (
        UniqueConstraint("recipe_id", "position"),
        CheckConstraint("position >= 0", name="position_non_negative"),
        CheckConstraint(check_in("type", NoteType), name="type"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    recipe_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("recipes.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(Text)
    related_to: Mapped[str | None] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
