"""Scheduled tasks arriving through Lambda Web Adapter's pass-through path (D99)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import IngestAttempt

INFRA = Path(__file__).resolve().parents[3] / "infra"
DOCKERFILE = Path(__file__).resolve().parents[1] / "Dockerfile"


async def _attempts(session: AsyncSession, *ages: int) -> None:
    now = datetime.now(UTC)
    for age in ages:
        session.add(
            IngestAttempt(
                attempt_id=f"ing_age{age:03d}",
                created_at=now - timedelta(days=age),
                status="ok",
                model_id="m",
                prompt_version=1,
                duration_ms=1,
                input_summary={},
            )
        )
    await session.commit()


async def test_the_daily_prune_deletes_attempts_older_than_the_days(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    await _attempts(session, 45, 31, 29, 1)

    response = await client.post(
        "/internal/events", json={"task": "prune-ingest-attempts", "days": 30}
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"task": "prune-ingest-attempts", "deleted": 2}
    left = (await session.scalars(select(IngestAttempt.attempt_id).order_by("attempt_id"))).all()
    assert left == ["ing_age001", "ing_age029"]


async def test_unknown_tasks_and_bad_days_are_refused(client: httpx.AsyncClient) -> None:
    for body in (
        {"task": "drop-everything", "days": 30},
        {"task": "prune-ingest-attempts", "days": 0},
        {"source": "aws.events", "detail": {}},
    ):
        response = await client.post("/internal/events", json=body)
        assert response.status_code == 422, body


async def test_the_route_is_not_in_the_openapi_document(client: httpx.AsyncClient) -> None:
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert not any(path.startswith("/internal") for path in paths)


def test_the_route_is_the_pass_through_path_and_api_gateway_does_not_route_it() -> None:
    assert "AWS_LWA_PASS_THROUGH_PATH=/internal/events" in DOCKERFILE.read_text()
    assert "/internal" not in (INFRA / "api_gateway.tf").read_text()
