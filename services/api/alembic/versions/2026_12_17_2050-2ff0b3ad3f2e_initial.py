"""initial

Revision ID: 2ff0b3ad3f2e
Revises:
Create Date: 2026-12-17 20:50:42.563734

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "2ff0b3ad3f2e"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
