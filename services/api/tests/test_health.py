import httpx

from app.config import Settings
from app.main import create_app
from tests.conftest import ClientFactory


async def test_health_reports_ok_when_database_is_reachable(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_health_reports_503_when_database_is_unreachable(client_for: ClientFactory) -> None:
    # Nothing listens on port 1, so the connection is refused right away.
    unreachable = Settings(
        database_url="postgresql://nobody:nothing@127.0.0.1:1/none",
        db_connect_timeout=1,
    )

    async with client_for(create_app(unreachable)) as client:
        response = await client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}
