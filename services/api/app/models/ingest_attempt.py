from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.enums import IngestStatus, check_in


class IngestAttempt(Base):
    """One call to ``POST /ingest``: what was asked, what the model answered and how it ended.

    Never holds the images, only a summary of them. Old rows are deleted with
    ``python -m app.ingest prune``.
    """

    __tablename__ = "ingest_attempts"
    __table_args__ = (
        CheckConstraint(check_in("status", IngestStatus), name="status"),
        Index("ix_ingest_attempts_created_at", "created_at"),
    )

    attempt_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    status: Mapped[str] = mapped_column(String(20))
    model_id: Mapped[str] = mapped_column(String(200))
    prompt_version: Mapped[int] = mapped_column(Integer)
    stop_reason: Mapped[str | None] = mapped_column(String(50))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)
    # boto3's own retries (network, throttling): ResponseMetadata.RetryAttempts.
    retry_attempts: Mapped[int | None] = mapped_column(Integer)
    # Text length, image count, and bytes and dimensions of each image before and after shrinking.
    input_summary: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Why it failed: max_tokens, invalid_response, no_tool_use, bedrock_error, timeout, bad_input.
    error_reason: Mapped[str | None] = mapped_column(String(30))
    error_message: Mapped[str | None] = mapped_column(Text)
    # The exact Pydantic validation errors, when the model's answer did not validate.
    error_detail: Mapped[list[Any] | None] = mapped_column(JSONB)
    # The tool use's JSON, or the text when the model did not call the tool.
    raw_response: Mapped[str | None] = mapped_column(Text)
