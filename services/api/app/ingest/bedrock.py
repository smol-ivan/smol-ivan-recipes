"""Claude on Amazon Bedrock through the Converse API.

The model is forced to call one tool whose input schema is ``RecipeDraft``'s JSON Schema, so it
can only answer with a recipe in that shape; the answer is validated again with Pydantic. The
token usage of every call is logged to keep an eye on cost.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Any

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError, ReadTimeoutError
from pydantic import ValidationError

from app.config import Settings
from app.ingest.images import PreparedImage
from app.ingest.prompt import SYSTEM_PROMPT, TOOL_NAME, user_prompt
from app.schemas.ingest import RecipeDraft, TokenUsage

if TYPE_CHECKING:
    from mypy_boto3_bedrock_runtime import BedrockRuntimeClient

logger = logging.getLogger(__name__)


class IngestError(Exception):
    """The model could not give a recipe. ``timeout`` tells a timeout from a bad answer."""

    def __init__(self, message: str, *, timeout: bool = False) -> None:
        super().__init__(message)
        self.timeout = timeout


@dataclass(frozen=True)
class Extraction:
    draft: RecipeDraft
    usage: TokenUsage


@lru_cache
def get_bedrock_client(region: str, timeout_s: float) -> "BedrockRuntimeClient":
    """A bedrock-runtime client. Credentials come from boto3's standard chain (AWS_PROFILE...)."""
    config = BotoConfig(
        connect_timeout=min(timeout_s, 10),
        read_timeout=timeout_s,
        retries={"max_attempts": 2, "mode": "standard"},
    )
    return boto3.client("bedrock-runtime", region_name=region, config=config)


def tool_config() -> dict[str, Any]:
    """The forced tool: its input schema is the JSON Schema of ``RecipeDraft``."""
    return {
        "tools": [
            {
                "toolSpec": {
                    "name": TOOL_NAME,
                    "description": "Submit the recipe found in the content.",
                    "inputSchema": {"json": RecipeDraft.model_json_schema()},
                }
            }
        ],
        "toolChoice": {"tool": {"name": TOOL_NAME}},
    }


def _build_messages(text: str | None, images: Sequence[PreparedImage]) -> list[dict[str, Any]]:
    content: list[dict[str, Any]] = [{"text": user_prompt(text=text, image_count=len(images))}]
    content += [
        {"image": {"format": image.format, "source": {"bytes": image.data}}} for image in images
    ]
    return [{"role": "user", "content": content}]


async def extract_recipe(
    client: "BedrockRuntimeClient",
    settings: Settings,
    *,
    text: str | None,
    images: Sequence[PreparedImage],
) -> Extraction:
    """Ask the model for the recipe in ``text`` and ``images``. Raises ``IngestError``."""
    request: dict[str, Any] = {
        "modelId": settings.bedrock_model_id,
        "system": [{"text": SYSTEM_PROMPT}],
        "messages": _build_messages(text, images),
        "inferenceConfig": {"maxTokens": settings.ingest_max_tokens},
        "toolConfig": tool_config(),
    }
    try:
        # boto3 is blocking: keep it off the event loop.
        response = await asyncio.to_thread(client.converse, **request)
    except ReadTimeoutError as error:
        logger.warning("Bedrock timed out after %s s", settings.ingest_timeout_s)
        raise IngestError("The model took too long to answer", timeout=True) from error
    except (ClientError, BotoCoreError) as error:
        # The message may name the account or the profile: log it, do not return it.
        logger.exception("Bedrock call failed")
        raise IngestError("Bedrock could not process the request") from error

    return _parse(response, settings)


def _parse(response: Any, settings: Settings) -> Extraction:
    raw_usage = response.get("usage") or {}
    usage = TokenUsage(
        input_tokens=int(raw_usage.get("inputTokens", 0)),
        output_tokens=int(raw_usage.get("outputTokens", 0)),
        model_id=settings.bedrock_model_id,
    )
    logger.info(
        "Bedrock ingest: model=%s input_tokens=%d output_tokens=%d stop_reason=%s",
        usage.model_id,
        usage.input_tokens,
        usage.output_tokens,
        response.get("stopReason"),
    )
    if response.get("stopReason") == "max_tokens":
        raise IngestError(
            "The recipe is too long for the output limit; paste less text or fewer screenshots"
        )

    blocks = (response.get("output") or {}).get("message", {}).get("content", [])
    tool_use = next(
        (b["toolUse"] for b in blocks if "toolUse" in b and b["toolUse"].get("name") == TOOL_NAME),
        None,
    )
    if tool_use is None:
        raise IngestError("The model did not return a recipe")
    try:
        draft = RecipeDraft.model_validate(tool_use.get("input"))
    except ValidationError as error:
        logger.warning("Bedrock returned an invalid recipe: %d errors", error.error_count())
        raise IngestError("The model returned a recipe that is not valid") from error
    return Extraction(draft=draft, usage=usage)
