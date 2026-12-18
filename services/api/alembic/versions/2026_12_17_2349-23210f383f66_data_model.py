"""data model: ingredients, unit conversions, recipes, steps, notes and tags

Revision ID: 23210f383f66
Revises: 2ff0b3ad3f2e
Create Date: 2026-12-17 23:49:36.304532

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "23210f383f66"
down_revision: str | Sequence[str] | None = "2ff0b3ad3f2e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Accent-insensitive ingredient search ("salmon" finds "Salmón"). Available on Neon and Aurora.
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")
    op.create_table(
        "ingredients",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "aliases", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("kcal", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column("protein_g", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column("carbs_g", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column("fat_g", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column("fiber_g", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column("sugar_g", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column("sodium_mg", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column("density_g_per_ml", sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "source IN ('usda', 'off', 'manual')", name=op.f("ck_ingredients_source")
        ),
        sa.CheckConstraint("carbs_g >= 0", name=op.f("ck_ingredients_carbs_g_non_negative")),
        sa.CheckConstraint("density_g_per_ml > 0", name=op.f("ck_ingredients_density_positive")),
        sa.CheckConstraint("fat_g >= 0", name=op.f("ck_ingredients_fat_g_non_negative")),
        sa.CheckConstraint("fiber_g >= 0", name=op.f("ck_ingredients_fiber_g_non_negative")),
        sa.CheckConstraint("kcal >= 0", name=op.f("ck_ingredients_kcal_non_negative")),
        sa.CheckConstraint("protein_g >= 0", name=op.f("ck_ingredients_protein_g_non_negative")),
        sa.CheckConstraint("sodium_mg >= 0", name=op.f("ck_ingredients_sodium_mg_non_negative")),
        sa.CheckConstraint("sugar_g >= 0", name=op.f("ck_ingredients_sugar_g_non_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingredients")),
        sa.UniqueConstraint("name", name=op.f("uq_ingredients_name")),
    )
    op.create_index(
        "ix_ingredients_source_source_id", "ingredients", ["source", "source_id"], unique=False
    )
    op.create_table(
        "recipes",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=True),
        sa.Column("servings", sa.Integer(), nullable=False),
        sa.Column("prep_min", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cook_min", sa.Integer(), server_default="0", nullable=False),
        sa.Column("fridge_days", sa.Integer(), nullable=True),
        sa.Column("freezer_days", sa.Integer(), nullable=True),
        sa.Column("image_url", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default="draft", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "category IN ('comida', 'crema_sopa', 'guarnicion', 'salsa', 'postre', 'bebida', "
            "'snack', 'basicos')",
            name=op.f("ck_recipes_category"),
        ),
        sa.CheckConstraint(
            "role IN ('complete', 'protein', 'base', 'side', 'sauce')", name=op.f("ck_recipes_role")
        ),
        sa.CheckConstraint(
            "slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name=op.f("ck_recipes_slug_format")
        ),
        sa.CheckConstraint("status IN ('draft', 'published')", name=op.f("ck_recipes_status")),
        sa.CheckConstraint("cook_min >= 0", name=op.f("ck_recipes_cook_min_non_negative")),
        sa.CheckConstraint("freezer_days >= 0", name=op.f("ck_recipes_freezer_days_non_negative")),
        sa.CheckConstraint("fridge_days >= 0", name=op.f("ck_recipes_fridge_days_non_negative")),
        sa.CheckConstraint("prep_min >= 0", name=op.f("ck_recipes_prep_min_non_negative")),
        sa.CheckConstraint("servings > 0", name=op.f("ck_recipes_servings_positive")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recipes")),
        sa.UniqueConstraint("slug", name=op.f("uq_recipes_slug")),
    )
    op.create_index(op.f("ix_recipes_category"), "recipes", ["category"], unique=False)
    op.create_index(op.f("ix_recipes_role"), "recipes", ["role"], unique=False)
    op.create_index(op.f("ix_recipes_status"), "recipes", ["status"], unique=False)
    op.create_table(
        "tags",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tags")),
    )
    op.create_index("uq_tags_name_lower", "tags", [sa.literal_column("lower(name)")], unique=True)
    op.create_table(
        "recipe_ingredients",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("recipe_id", sa.BigInteger(), nullable=False),
        sa.Column("ingredient_id", sa.BigInteger(), nullable=False),
        sa.Column("quantity_g", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("display_quantity", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("display_unit", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("group_name", sa.Text(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("optional", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.CheckConstraint(
            "position >= 0", name=op.f("ck_recipe_ingredients_position_non_negative")
        ),
        sa.CheckConstraint(
            "quantity_g > 0", name=op.f("ck_recipe_ingredients_quantity_g_positive")
        ),
        sa.ForeignKeyConstraint(
            ["ingredient_id"],
            ["ingredients.id"],
            name=op.f("fk_recipe_ingredients_ingredient_id_ingredients"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recipe_id"],
            ["recipes.id"],
            name=op.f("fk_recipe_ingredients_recipe_id_recipes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recipe_ingredients")),
        sa.UniqueConstraint(
            "recipe_id", "position", name=op.f("uq_recipe_ingredients_recipe_id_position")
        ),
    )
    op.create_index(
        op.f("ix_recipe_ingredients_ingredient_id"),
        "recipe_ingredients",
        ["ingredient_id"],
        unique=False,
    )
    op.create_table(
        "recipe_notes",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("recipe_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("related_to", sa.Text(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "type IN ('substitution', 'technique', 'equipment', 'note')",
            name=op.f("ck_recipe_notes_type"),
        ),
        sa.CheckConstraint("position >= 0", name=op.f("ck_recipe_notes_position_non_negative")),
        sa.ForeignKeyConstraint(
            ["recipe_id"],
            ["recipes.id"],
            name=op.f("fk_recipe_notes_recipe_id_recipes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recipe_notes")),
        sa.UniqueConstraint(
            "recipe_id", "position", name=op.f("uq_recipe_notes_recipe_id_position")
        ),
    )
    op.create_table(
        "recipe_tags",
        sa.Column("recipe_id", sa.BigInteger(), nullable=False),
        sa.Column("tag_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["recipe_id"],
            ["recipes.id"],
            name=op.f("fk_recipe_tags_recipe_id_recipes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_id"], ["tags.id"], name=op.f("fk_recipe_tags_tag_id_tags"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("recipe_id", "tag_id", name=op.f("pk_recipe_tags")),
    )
    op.create_index("ix_recipe_tags_tag_id", "recipe_tags", ["tag_id"], unique=False)
    op.create_table(
        "steps",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("recipe_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column("stage_label", sa.Text(), nullable=True),
        sa.Column("condition_label", sa.Text(), nullable=True),
        sa.CheckConstraint("position >= 0", name=op.f("ck_steps_position_non_negative")),
        sa.ForeignKeyConstraint(
            ["recipe_id"],
            ["recipes.id"],
            name=op.f("fk_steps_recipe_id_recipes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_steps")),
        sa.UniqueConstraint("recipe_id", "position", name=op.f("uq_steps_recipe_id_position")),
    )
    op.create_table(
        "unit_conversions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("ingredient_id", sa.BigInteger(), nullable=False),
        sa.Column("unit", sa.Text(), nullable=False),
        sa.Column("grams", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.CheckConstraint("grams > 0", name=op.f("ck_unit_conversions_grams_positive")),
        sa.ForeignKeyConstraint(
            ["ingredient_id"],
            ["ingredients.id"],
            name=op.f("fk_unit_conversions_ingredient_id_ingredients"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_unit_conversions")),
        sa.UniqueConstraint(
            "ingredient_id", "unit", name=op.f("uq_unit_conversions_ingredient_id_unit")
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("unit_conversions")
    op.drop_table("steps")
    op.drop_index("ix_recipe_tags_tag_id", table_name="recipe_tags")
    op.drop_table("recipe_tags")
    op.drop_table("recipe_notes")
    op.drop_index(op.f("ix_recipe_ingredients_ingredient_id"), table_name="recipe_ingredients")
    op.drop_table("recipe_ingredients")
    op.drop_index("uq_tags_name_lower", table_name="tags")
    op.drop_table("tags")
    op.drop_index(op.f("ix_recipes_status"), table_name="recipes")
    op.drop_index(op.f("ix_recipes_role"), table_name="recipes")
    op.drop_index(op.f("ix_recipes_category"), table_name="recipes")
    op.drop_table("recipes")
    op.drop_index("ix_ingredients_source_source_id", table_name="ingredients")
    op.drop_table("ingredients")
    op.execute("DROP EXTENSION IF EXISTS unaccent")
