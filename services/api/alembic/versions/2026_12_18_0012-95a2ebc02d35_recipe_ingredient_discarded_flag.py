"""recipe ingredient discarded flag: strained or thrown away, adds no nutrition

Revision ID: 95a2ebc02d35
Revises: 23210f383f66
Create Date: 2026-12-18 00:12:44.443518

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "95a2ebc02d35"
down_revision: str | Sequence[str] | None = "23210f383f66"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # The server default fills existing rows, so the column can be NOT NULL right away.
    op.add_column(
        "recipe_ingredients",
        sa.Column("discarded", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("recipe_ingredients", "discarded")
