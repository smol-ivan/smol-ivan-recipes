"""ingredients.source accepts 'ai': nutrients estimated by the model, pending review

Revision ID: d4a7b1c2e9f3
Revises: c088b03c7d91
Create Date: 2026-12-20 10:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4a7b1c2e9f3"
down_revision: str | Sequence[str] | None = "c088b03c7d91"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(op.f("ck_ingredients_source"), "ingredients", type_="check")
    op.create_check_constraint(
        op.f("ck_ingredients_source"), "ingredients", "source IN ('usda', 'off', 'manual', 'ai')"
    )


def downgrade() -> None:
    """Downgrade schema."""
    # Rows estimated by the model have no equivalent in the old set: they become manual.
    op.execute("UPDATE ingredients SET source = 'manual' WHERE source = 'ai'")
    op.drop_constraint(op.f("ck_ingredients_source"), "ingredients", type_="check")
    op.create_check_constraint(
        op.f("ck_ingredients_source"), "ingredients", "source IN ('usda', 'off', 'manual')"
    )
