"""Claude on Amazon Bedrock through the Converse API.

The model is forced to call one tool whose input schema is ``RecipeDraft``'s JSON Schema, so it
can only answer with a recipe in that shape; the answer is validated again with Pydantic. The
token usage of every call is logged to keep an eye on cost.
"""

import asyncio
import json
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
    """The model could not give a recipe.

    ``reason`` is one of ``timeout``, ``bedrock_error``, ``max_tokens``, ``no_tool_use`` or
    ``invalid_response``. Everything known about the call is kept, so the attempt log can record
    it: the stop reason, the tokens, the model's raw answer and the validation errors.
    """

    def __init__(
        self,
        message: str,
        *,
        reason: str,
        stop_reason: str | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        retry_attempts: int | None = None,
        raw_response: str | None = None,
        validation_errors: list[Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.stop_reason = stop_reason
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.retry_attempts = retry_attempts
        self.raw_response = raw_response
        self.validation_errors = validation_errors

    @property
    def timeout(self) -> bool:
        return self.reason == "timeout"


@dataclass(frozen=True)
class Extraction:
    draft: RecipeDraft
    usage: TokenUsage
    stop_reason: str | None
    raw_response: str
    retry_attempts: int | None


@lru_cache
def get_bedrock_client(region: str, timeout_s: float) -> "BedrockRuntimeClient":
    """A bedrock-runtime client. Credentials come from boto3's standard chain (AWS_PROFILE...).

    No automatic retries (``max_attempts`` counts the first call): boto3 also retries a read
    timeout, and a second wait would pass the 30 s that API Gateway gives the whole request, so
    the attempt would never be recorded. A failed call is recorded and the person decides (D59).
    """
    config = BotoConfig(
        connect_timeout=min(timeout_s, 5),
        read_timeout=timeout_s,
        retries={"max_attempts": 1, "mode": "standard"},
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
        raise IngestError("The model took too long to answer", reason="timeout") from error
    except (ClientError, BotoCoreError) as error:
        # The message may name the account or the profile: log it, do not return it.
        logger.exception("Bedrock call failed")
        raise IngestError(
            "Bedrock could not process the request",
            reason="bedrock_error",
            retry_attempts=_retry_attempts(getattr(error, "response", None)),
        ) from error

    return _parse(response, settings)


def _retry_attempts(response: Any) -> int | None:
    """How many times boto3 retried the call itself (network, throttling)."""
    value = ((response or {}).get("ResponseMetadata") or {}).get("RetryAttempts")
    return int(value) if value is not None else None


def _raw_answer(blocks: list[dict[str, Any]], tool_use: dict[str, Any] | None) -> str:
    """The model's answer as text: the tool use's JSON, or its plain text if it did not call it."""
    if tool_use is not None:
        return json.dumps(tool_use.get("input"), ensure_ascii=False)
    texts = [block["text"] for block in blocks if isinstance(block.get("text"), str)]
    return "\n".join(texts) if texts else json.dumps(blocks, ensure_ascii=False, default=str)


def _parse(response: Any, settings: Settings) -> Extraction:
    raw_usage = response.get("usage") or {}
    usage = TokenUsage(
        input_tokens=int(raw_usage.get("inputTokens", 0)),
        output_tokens=int(raw_usage.get("outputTokens", 0)),
        model_id=settings.bedrock_model_id,
    )
    stop_reason = response.get("stopReason")
    retries = _retry_attempts(response)
    logger.info(
        "Bedrock ingest: model=%s input_tokens=%d output_tokens=%d stop_reason=%s",
        usage.model_id,
        usage.input_tokens,
        usage.output_tokens,
        stop_reason,
    )

    blocks = (response.get("output") or {}).get("message", {}).get("content", [])
    tool_use = next(
        (b["toolUse"] for b in blocks if "toolUse" in b and b["toolUse"].get("name") == TOOL_NAME),
        None,
    )
    known: dict[str, Any] = {
        "stop_reason": stop_reason,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "retry_attempts": retries,
        "raw_response": _raw_answer(blocks, tool_use),
    }

    if stop_reason == "max_tokens":
        raise IngestError(
            "The model's answer was cut off by the token limit "
            f"(INGEST_MAX_TOKENS={settings.ingest_max_tokens}); "
            "paste less text or fewer screenshots, or raise the limit",
            reason="max_tokens",
            **known,
        )
    if tool_use is None:
        raise IngestError("The model did not return a recipe", reason="no_tool_use", **known)
    try:
        draft = RecipeDraft.model_validate(tool_use.get("input"))
    except ValidationError as error:
        logger.warning("Bedrock returned an invalid recipe: %d errors", error.error_count())
        raise IngestError(
            "The model returned a recipe that is not valid",
            reason="invalid_response",
            validation_errors=json.loads(error.json(include_url=False)),
            **known,
        ) from error
    return Extraction(
        draft=draft,
        usage=usage,
        stop_reason=stop_reason,
        raw_response=known["raw_response"],
        retry_attempts=retries,
    )
