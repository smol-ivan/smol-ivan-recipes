"""Every call to POST /ingest leaves an attempt, whatever the outcome."""

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from botocore.exceptions import ClientError, ReadTimeoutError
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingest.attempts import estimated_cost_usd, new_attempt_id, prune_attempts
from app.ingest.prompt import PROMPT_VERSION
from app.models import IngestAttempt
from tests.test_ingest import DRAFT, FakeBedrock, bedrock, png, tool_response  # noqa: F401

ID_PATTERN = r"^ing_[a-z0-9]{6}$"


async def attempt_of(client: httpx.AsyncClient, attempt_id: str) -> dict[str, Any]:
    response = await client.get(f"/ingest/attempts/{attempt_id}")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_successful_attempt(client: httpx.AsyncClient, bedrock: FakeBedrock) -> None:  # noqa: F811
    response = await client.post(
        "/ingest",
        data={"text": "Salmón glaseado"},
        files=[("images", ("shot.png", png((4000, 3000)), "image/png"))],
    )
    assert response.status_code == 200, response.text
    attempt_id = response.json()["attempt_id"]
    assert attempt_id.startswith("ing_")

    attempt = await attempt_of(client, attempt_id)
    assert attempt["status"] == "ok"
    assert attempt["error_reason"] is None
    assert attempt["prompt_version"] == PROMPT_VERSION
    assert attempt["model_id"] == "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    assert attempt["stop_reason"] == "tool_use"
    assert (attempt["input_tokens"], attempt["output_tokens"]) == (1200, 800)
    assert attempt["estimated_cost_usd"] == 0.0052
    assert attempt["duration_ms"] >= 0
    # The raw answer is the tool use's JSON.
    assert json.loads(attempt["raw_response"]) == DRAFT

    summary = attempt["input_summary"]
    assert (summary["text_chars"], summary["image_count"]) == (15, 1)
    (image,) = summary["images"]
    assert (image["original_width"], image["original_height"]) == (4000, 3000)
    assert max(image["sent_width"], image["sent_height"]) == 1568
    assert image["sent_bytes"] > 0 < image["original_bytes"]
    # Sizes only: the pixels are never stored.
    assert "\\xff" not in json.dumps(attempt) and "bytes'" not in json.dumps(attempt)


async def test_invalid_response_records_the_exact_validation_error(
    client: httpx.AsyncClient,
    bedrock: FakeBedrock,  # noqa: F811
) -> None:
    bedrock.response = tool_response({**DRAFT, "category": "not-a-category"})
    response = await client.post("/ingest", data={"text": "x"})

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail["reason"] == "invalid_response"
    assert detail["attempt_id"].startswith("ing_")
    assert "not valid" in detail["message"]

    attempt = await attempt_of(client, detail["attempt_id"])
    assert attempt["status"] == "invalid_response"
    assert attempt["error_reason"] == "invalid_response"
    assert attempt["stop_reason"] == "tool_use"
    assert (attempt["input_tokens"], attempt["output_tokens"]) == (1200, 800)
    (error,) = attempt["error_detail"]
    assert error["loc"] == ["category"]
    assert error["type"] == "enum"
    assert json.loads(attempt["raw_response"])["category"] == "not-a-category"


async def test_text_answer_without_the_tool_keeps_the_text(
    client: httpx.AsyncClient,
    bedrock: FakeBedrock,  # noqa: F811
) -> None:
    bedrock.response = {
        "output": {"message": {"role": "assistant", "content": [{"text": "Here is a poem"}]}},
        "stopReason": "end_turn",
        "usage": {"inputTokens": 10, "outputTokens": 5},
    }
    response = await client.post("/ingest", data={"text": "x"})
    detail = response.json()["detail"]
    assert (response.status_code, detail["reason"]) == (502, "no_tool_use")

    attempt = await attempt_of(client, detail["attempt_id"])
    assert attempt["status"] == "invalid_response"
    assert attempt["raw_response"] == "Here is a poem"
    assert attempt["stop_reason"] == "end_turn"


async def test_output_cut_by_the_token_limit_says_so(
    client: httpx.AsyncClient,
    bedrock: FakeBedrock,  # noqa: F811
) -> None:
    bedrock.response = tool_response({"title": "cut"}, stop="max_tokens")
    response = await client.post("/ingest", data={"text": "x"})

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail["reason"] == "max_tokens"
    assert "cut off by the token limit" in detail["message"]
    assert "INGEST_MAX_TOKENS=4096" in detail["message"]

    attempt = await attempt_of(client, detail["attempt_id"])
    assert attempt["status"] == "invalid_response"
    assert attempt["error_reason"] == "max_tokens"
    assert attempt["stop_reason"] == "max_tokens"
    assert json.loads(attempt["raw_response"]) == {"title": "cut"}


async def test_bedrock_error_is_recorded_and_the_retries_kept(
    client: httpx.AsyncClient,
    bedrock: FakeBedrock,  # noqa: F811
) -> None:
    error_response: Any = {
        "Error": {"Code": "ThrottlingException", "Message": "arn:aws:iam::123:user/me"},
        "ResponseMetadata": {"RetryAttempts": 2},
    }
    bedrock.response = ClientError(error_response, "Converse")
    response = await client.post("/ingest", data={"text": "x"})

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail["reason"] == "bedrock_error"
    assert "arn:" not in response.text

    attempt = await attempt_of(client, detail["attempt_id"])
    assert attempt["status"] == "bedrock_error"
    assert attempt["retry_attempts"] == 2
    assert attempt["input_tokens"] is None
    assert "arn:" not in json.dumps(attempt)
    # No automatic retry of ours: the model was called once.
    assert len(bedrock.calls) == 1


async def test_timeout_is_recorded(
    client: httpx.AsyncClient,
    bedrock: FakeBedrock,  # noqa: F811
) -> None:
    bedrock.response = ReadTimeoutError(endpoint_url="https://bedrock-runtime")
    response = await client.post("/ingest", data={"text": "x"})

    assert response.status_code == 504
    detail = response.json()["detail"]
    attempt = await attempt_of(client, detail["attempt_id"])
    assert (attempt["status"], attempt["error_reason"]) == ("timeout", "timeout")
    assert len(bedrock.calls) == 1


async def test_bad_input_is_recorded_without_calling_the_model(
    client: httpx.AsyncClient,
    bedrock: FakeBedrock,  # noqa: F811
) -> None:
    response = await client.post("/ingest", data={"text": "   "})

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["reason"] == "bad_input"
    assert detail["message"] == "Send some text or at least one image"
    attempt = await attempt_of(client, detail["attempt_id"])
    assert attempt["status"] == "bad_input"
    assert attempt["input_tokens"] is None
    assert attempt["estimated_cost_usd"] is None
    assert bedrock.calls == []


async def test_rejected_image_is_recorded(
    client: httpx.AsyncClient,
    bedrock: FakeBedrock,  # noqa: F811
) -> None:
    files = [
        ("images", ("ok.png", png(), "image/png")),
        ("images", ("bad.png", b"not an image", "image/png")),
    ]
    response = await client.post("/ingest", files=files)

    assert response.status_code == 422
    attempt = await attempt_of(client, response.json()["detail"]["attempt_id"])
    assert attempt["status"] == "bad_input"
    assert "bad.png" in attempt["error_message"]
    # Two sent, one was already shrunk when the second was rejected.
    assert attempt["input_summary"]["image_count"] == 2
    assert len(attempt["input_summary"]["images"]) == 1


async def test_attempts_list_and_unknown_id(
    client: httpx.AsyncClient,
    bedrock: FakeBedrock,  # noqa: F811
) -> None:
    ids = []
    for _ in range(3):
        ids.append((await client.post("/ingest", data={"text": "x"})).json()["attempt_id"])
    assert len(set(ids)) == 3

    listing = (await client.get("/ingest/attempts", params={"limit": 2})).json()
    # (Same-transaction rows share one now(), so the order of ties is not asserted here.)
    assert len(listing) == 2
    assert {row["attempt_id"] for row in listing} <= set(ids)
    assert "raw_response" not in listing[0]
    assert listing[0]["status"] == "ok"

    assert (await client.get("/ingest/attempts/ing_nope00")).status_code == 404
    assert (await client.get("/ingest/attempts", params={"limit": 0})).status_code == 422


async def test_failure_to_record_does_not_hide_the_result(
    client: httpx.AsyncClient,
    bedrock: FakeBedrock,  # noqa: F811
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken_commit(self: AsyncSession) -> None:
        raise RuntimeError("database is down")

    monkeypatch.setattr(AsyncSession, "commit", broken_commit)
    response = await client.post("/ingest", data={"text": "x"})
    assert response.status_code == 200


async def test_attempt_is_logged_as_one_json_line(
    client: httpx.AsyncClient,
    bedrock: FakeBedrock,  # noqa: F811
) -> None:
    lines: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(record.getMessage())

    logger = logging.getLogger("ingest.events")
    handler = Capture()
    logger.addHandler(handler)
    try:
        bedrock.response = tool_response({"title": "cut"}, stop="max_tokens")
        response = await client.post("/ingest", data={"text": "x"})
    finally:
        logger.removeHandler(handler)

    (line,) = lines
    event = json.loads(line)
    assert event["attempt_id"] == response.json()["detail"]["attempt_id"]
    assert event["status"] == "invalid_response"
    assert event["stop_reason"] == "max_tokens"
    assert (event["input_tokens"], event["output_tokens"]) == (1200, 800)
    assert isinstance(event["duration_ms"], int)
    assert event["prompt_version"] == PROMPT_VERSION
    # Nothing the person wrote or the model answered goes to the log.
    assert "raw_response" not in event and event.get("text") != "x"


async def test_prune_deletes_only_old_attempts(session: AsyncSession) -> None:
    now = datetime.now(UTC)
    for name, age in (("ing_old000", 40), ("ing_new000", 2)):
        session.add(
            IngestAttempt(
                attempt_id=name,
                created_at=now - timedelta(days=age),
                status="ok",
                model_id="m",
                prompt_version=1,
                duration_ms=1,
                input_summary={},
            )
        )
    await session.commit()

    assert await prune_attempts(session, days=30, dry_run=True) == 1
    assert await prune_attempts(session, days=30) == 1
    left = (await session.scalars(select(IngestAttempt.attempt_id))).all()
    assert left == ["ing_new000"]


def test_ids_are_short_and_readable() -> None:
    import re

    ids = {new_attempt_id() for _ in range(200)}
    assert len(ids) == 200
    assert all(re.match(ID_PATTERN, i) for i in ids)


def test_cost_needs_a_known_model() -> None:
    model = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    assert estimated_cost_usd(model, 3117, 1597) == 0.0111
    assert estimated_cost_usd("unknown-model", 10, 10) is None
    assert estimated_cost_usd(model, None, None) is None
