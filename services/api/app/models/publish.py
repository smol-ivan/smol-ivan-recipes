from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Identity,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.enums import PendingChangeKind, PublishStatus, check_in


class PendingChange(Base):
    """A change that the public site does not show yet (D96, D97).

    Recorded in the same transaction as the change itself. Rows are deleted only when a site
    deploy launched by ``POST /admin/publish`` ends well, up to that deploy's
    ``covers_change_id``. No foreign keys: a deleted recipe must still be listed, so the slug and
    title are copied when the change is recorded.
    """

    __tablename__ = "pending_changes"
    __table_args__ = (
        CheckConstraint(check_in("kind", PendingChangeKind), name="kind"),
        Index("ix_pending_changes_recipe_id", "recipe_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    recipe_id: Mapped[int] = mapped_column(Integer)
    recipe_slug: Mapped[str] = mapped_column(Text)
    recipe_title: Mapped[str] = mapped_column(Text)
    # Only for ingredient_updated: the ingredient that changed in this recipe.
    ingredient_id: Mapped[int | None] = mapped_column(Integer)
    ingredient_name: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PublishRun(Base):
    """A site deploy launched with ``POST /admin/publish``: a GitHub Actions run of ci.yml."""

    __tablename__ = "publish_runs"
    __table_args__ = (
        CheckConstraint(check_in("status", PublishStatus), name="status"),
        Index("ix_publish_runs_requested_at", "requested_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    github_run_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    html_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    # GitHub's conclusion of the deploy job (success, failure, cancelled, skipped...).
    conclusion: Mapped[str | None] = mapped_column(String(30))
    # Highest pending_changes.id when the deploy was launched: a success clears up to here, so a
    # change saved while the site was building stays pending.
    covers_change_id: Mapped[int] = mapped_column(BigInteger)
    error_message: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
