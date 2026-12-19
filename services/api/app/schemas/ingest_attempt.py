"""Schemas of the ingest attempt log (``GET /ingest/attempts``)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import IngestStatus


class IngestAttemptSummary(BaseModel):
    attempt_id: str
    created_at: datetime
    status: IngestStatus
    error_reason: str | None
    model_id: str
    input_tokens: int | None
    output_tokens: int | None
    estimated_cost_usd: float | None = Field(
        description="Approximate: computed with the current price table; null for unknown models."
    )
    duration_ms: int


class IngestAttemptDetail(IngestAttemptSummary):
    prompt_version: int
    stop_reason: str | None
    retry_attempts: int | None = Field(description="Retries made by boto3 itself (network).")
    input_summary: dict[str, Any] = Field(
        description="Text length and, per image, bytes and size before and after shrinking."
    )
    error_message: str | None
    error_detail: list[Any] | None = Field(description="The exact validation errors, if any.")
    raw_response: str | None = Field(
        description="The model's tool use as JSON, or its text if it did not call the tool."
    )
