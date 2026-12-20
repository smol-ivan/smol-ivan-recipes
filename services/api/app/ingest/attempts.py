"""Record every call to ``POST /ingest`` (the ``ingest_attempts`` table) and log it as JSON.

The recorder collects what is known while the request runs and writes it once, whatever the
outcome. There are no automatic retries here: a failure is recorded and the person decides.
"""

import json
import logging
import secrets
import sys
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingest.bedrock import Extraction, IngestError
from app.ingest.prompt import PROMPT_VERSION
from app.models import IngestAttempt
from app.models.enums import IngestStatus

# One JSON object per line, on stdout: ready for CloudWatch Logs.
events = logging.getLogger("ingest.events")
logger = logging.getLogger(__name__)

# No look-alike characters (0/o, 1/l/i): the id is read aloud and copied by hand.
_ID_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"

# US dollars per million tokens (input, output). Approximate: prices change, so the cost is
# computed when an attempt is served and is not stored. Unknown models have no cost.
PRICES_USD_PER_MTOK: dict[str, tuple[float, float]] = {
    "us.anthropic.claude-haiku-4-5-20251001-v1:0": (1.0, 5.0),
}

_STATUS_BY_REASON = {
    "timeout": IngestStatus.TIMEOUT,
    "bedrock_error": IngestStatus.BEDROCK_ERROR,
    "bad_input": IngestStatus.BAD_INPUT,
    "max_tokens": IngestStatus.INVALID_RESPONSE,
    "no_tool_use": IngestStatus.INVALID_RESPONSE,
    "invalid_response": IngestStatus.INVALID_RESPONSE,
}


def new_attempt_id() -> str:
    """A short readable id such as ``ing_7f3k2a``."""
    return "ing_" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(6))


def estimated_cost_usd(
    model_id: str, input_tokens: int | None, output_tokens: int | None
) -> float | None:
    prices = PRICES_USD_PER_MTOK.get(model_id)
    if prices is None or input_tokens is None or output_tokens is None:
        return None
    return round((input_tokens * prices[0] + output_tokens * prices[1]) / 1_000_000, 5)


def configure_event_logging() -> None:
    """Send ``ingest.events`` to stdout as bare JSON lines (idempotent)."""
    if events.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    events.addHandler(handler)
    events.setLevel(logging.INFO)
    events.propagate = False


class AttemptRecorder:
    def __init__(self, model_id: str) -> None:
        self.attempt_id = new_attempt_id()
        self.model_id = model_id
        self._started = time.perf_counter()
        self.text_chars = 0
        self.image_count = 0
        self.images: list[dict[str, int]] = []
        self.status = IngestStatus.OK
        self.stop_reason: str | None = None
        self.input_tokens: int | None = None
        self.output_tokens: int | None = None
        self.retry_attempts: int | None = None
        self.raw_response: str | None = None
        self.error_reason: str | None = None
        self.error_message: str | None = None
        self.error_detail: list[Any] | None = None

    def input_received(self, *, text: str | None, image_count: int) -> None:
        self.text_chars = len(text) if text else 0
        self.image_count = image_count

    def succeeded(self, extraction: Extraction) -> None:
        self.status = IngestStatus.OK
        self.stop_reason = extraction.stop_reason
        self.input_tokens = extraction.usage.input_tokens
        self.output_tokens = extraction.usage.output_tokens
        self.retry_attempts = extraction.retry_attempts
        self.raw_response = extraction.raw_response

    def failed(self, reason: str, message: str) -> None:
        self.status = _STATUS_BY_REASON[reason]
        self.error_reason = reason
        self.error_message = message

    def model_failed(self, error: IngestError) -> None:
        self.failed(error.reason, str(error))
        self.stop_reason = error.stop_reason
        self.input_tokens = error.input_tokens
        self.output_tokens = error.output_tokens
        self.retry_attempts = error.retry_attempts
        self.raw_response = error.raw_response
        self.error_detail = error.validation_errors

    def error_body(self) -> dict[str, str | None]:
        """The ``detail`` of an error response: the message, the reason code and the attempt."""
        return {
            "message": self.error_message,
            "reason": self.error_reason,
            "attempt_id": self.attempt_id,
        }

    @property
    def duration_ms(self) -> int:
        return round((time.perf_counter() - self._started) * 1000)

    def _row(self) -> IngestAttempt:
        return IngestAttempt(
            attempt_id=self.attempt_id,
            status=self.status.value,
            model_id=self.model_id,
            prompt_version=PROMPT_VERSION,
            stop_reason=self.stop_reason,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            duration_ms=self.duration_ms,
            retry_attempts=self.retry_attempts,
            input_summary={
                "text_chars": self.text_chars,
                "image_count": self.image_count,
                "images": self.images,
            },
            error_reason=self.error_reason,
            error_message=self.error_message,
            error_detail=self.error_detail,
            raw_response=self.raw_response,
        )

    async def save(self, session: AsyncSession) -> None:
        """Write the attempt and log it. Never raises: it must not hide the real outcome."""
        row = self._row()
        events.info(
            json.dumps(
                {
                    "event": "ingest_attempt",
                    "attempt_id": row.attempt_id,
                    "status": row.status,
                    "error_reason": row.error_reason,
                    "stop_reason": row.stop_reason,
                    "input_tokens": row.input_tokens,
                    "output_tokens": row.output_tokens,
                    "duration_ms": row.duration_ms,
                    "model_id": row.model_id,
                    "prompt_version": row.prompt_version,
                }
            )
        )
        try:
            session.add(row)
            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("Could not record ingest attempt %s", row.attempt_id)


async def prune_attempts(session: AsyncSession, *, days: int, dry_run: bool = False) -> int:
    """Delete the attempts older than ``days`` days; return how many (would be) deleted."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    condition = IngestAttempt.created_at < cutoff
    if dry_run:
        count = select(func.count()).select_from(IngestAttempt).where(condition)
        return int((await session.execute(count)).scalar_one())
    result = await session.execute(delete(IngestAttempt).where(condition))
    await session.commit()
    return int(getattr(result, "rowcount", 0))
