"""Scheduled tasks (D99): EventBridge Scheduler invokes the Lambda with a JSON payload.

Lambda Web Adapter forwards events that are not HTTP requests as a POST to
``AWS_LWA_PASS_THROUGH_PATH`` (``/internal/events``, set in the Dockerfile), with the payload as
the body. API Gateway has no route for this path (every route is explicit, D79), so it cannot be
reached from the internet; it only accepts the tasks listed here. Not in the OpenAPI document.
"""

import json
import logging
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.db import SessionDep
from app.ingest.attempts import prune_attempts

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal", include_in_schema=False)


class PruneIngestAttempts(BaseModel):
    task: Literal["prune-ingest-attempts"]
    days: Annotated[int, Field(ge=1)]


class TaskResult(BaseModel):
    task: str
    deleted: int


@router.post("/events", response_model=TaskResult)
async def scheduled_event(event: PruneIngestAttempts, session: SessionDep) -> TaskResult:
    deleted = await prune_attempts(session, days=event.days)
    logger.info(json.dumps({"event": "scheduled_task", "task": event.task, "deleted": deleted}))
    return TaskResult(task=event.task, deleted=deleted)
