"""Pending changes of the public site and /admin/publish, with GitHub's API mocked (respx)."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr

from app.api.publish import get_github
from app.config import Settings, get_settings
from app.models.enums import PendingChangeKind, RecipeStatus
from app.publish.github import GitHubActions, TokenSource
from app.publish.service import DEPLOY_WEB_JOB
from app.repositories.publish import recipe_change_kind
from tests.test_ingredients_api import GARLIC
from tests.test_recipes_api import _recipe

REPO = "https://api.github.com/repos/smol-ivan/smol-ivan-recipes"
DISPATCH = f"{REPO}/actions/workflows/ci.yml/dispatches"
RUN_ID = 4242
RUN = f"{REPO}/actions/runs/{RUN_ID}"
JOBS = f"{RUN}/jobs"
RUN_HTML = f"https://github.com/smol-ivan/smol-ivan-recipes/actions/runs/{RUN_ID}"
PARAMETER = "/smol-ivan-recipes/prod/github-dispatch-token"
CI_YML = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "ci.yml"

P, D = RecipeStatus.PUBLISHED, RecipeStatus.DRAFT


# --- What counts as a pending change --------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (None, P, PendingChangeKind.RECIPE_CREATED),
        (None, D, None),
        (P, P, PendingChangeKind.RECIPE_UPDATED),
        (D, P, PendingChangeKind.RECIPE_PUBLISHED),
        (P, D, PendingChangeKind.RECIPE_UNPUBLISHED),
        (D, D, None),
        (P, None, PendingChangeKind.RECIPE_DELETED),
        (D, None, None),
        ("published", "published", PendingChangeKind.RECIPE_UPDATED),
    ],
)
def test_recipe_change_kind(
    before: RecipeStatus | None, after: RecipeStatus | None, expected: PendingChangeKind | None
) -> None:
    assert recipe_change_kind(before, after) == expected


# --- Fixtures -------------------------------------------------------------------------------


class FakeSsm:
    """Stands in for SSM: the value a reload reads, and how many times it was read."""

    def __init__(self, value: str) -> None:
        self.value = value
        self.reads = 0

    def __call__(self, name: str) -> str:
        assert name == PARAMETER
        self.reads += 1
        return self.value


@pytest.fixture
def settings() -> Settings:
    return Settings(
        publish_enabled=True,
        github_dispatch_token=SecretStr("old-token"),
        github_dispatch_token_ssm_parameter=PARAMETER,
    )


@pytest.fixture
def ssm() -> FakeSsm:
    return FakeSsm("old-token")


@pytest.fixture(autouse=True)
def publish_app(app: FastAPI, settings: Settings, ssm: FakeSsm) -> FastAPI:
    # One token source per test (the real one is per process), reading from the fake SSM.
    tokens = TokenSource("old-token", PARAMETER, loader=ssm)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_github] = lambda: GitHubActions(settings, tokens)
    return app


@pytest.fixture
def github() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def _dispatched() -> httpx.Response:
    return httpx.Response(
        200, json={"workflow_run_id": RUN_ID, "run_url": RUN, "html_url": RUN_HTML}
    )


def _run(status: str, conclusion: str | None = None) -> httpx.Response:
    return httpx.Response(
        200, json={"id": RUN_ID, "status": status, "conclusion": conclusion, "html_url": RUN_HTML}
    )


def _jobs(conclusion: str | None, name: str = DEPLOY_WEB_JOB) -> httpx.Response:
    jobs = [
        {"name": "Migrate database (prod)", "status": "completed", "conclusion": "skipped"},
        {"name": name, "status": "completed", "conclusion": conclusion},
    ]
    return httpx.Response(200, json={"total_count": len(jobs), "jobs": jobs})


async def _status(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await client.get("/admin/publish/status")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


async def _post(client: httpx.AsyncClient, body: dict[str, Any]) -> dict[str, Any]:
    response = await client.post("/recipes", json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


async def _patch(client: httpx.AsyncClient, slug: str, body: dict[str, Any]) -> None:
    response = await client.patch(f"/recipes/{slug}", json=body)
    assert response.status_code == 200, response.text


async def _kinds(client: httpx.AsyncClient) -> dict[str, list[str]]:
    return {item["slug"]: item["kinds"] for item in (await _status(client))["pending"]}


async def _published_recipe(client: httpx.AsyncClient, ids: dict[str, int]) -> dict[str, Any]:
    return await _post(client, _recipe(ids))


# --- Recording ------------------------------------------------------------------------------


async def test_nothing_pending_at_first(client: httpx.AsyncClient) -> None:
    data = await _status(client)
    assert data == {
        "enabled": True,
        "pending_count": 0,
        "pending": [],
        "pending_recipe_ids": [],
        "last_run": None,
        "github_error": None,
    }


async def test_creating_a_published_recipe_is_pending(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    recipe = await _published_recipe(client, ingredient_ids)
    data = await _status(client)
    assert data["pending_count"] == 1
    assert data["pending_recipe_ids"] == [recipe["id"]]
    item = data["pending"][0]
    assert item["slug"] == "salmon-con-soya"
    assert item["title"] == "Salmón con soya"
    assert item["kinds"] == ["recipe_created"]
    assert item["deleted"] is False


async def test_drafts_are_not_pending(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _post(client, _recipe(ingredient_ids, status="draft"))
    await _patch(client, "salmon-con-soya", {"title": "Otro título"})
    response = await client.delete("/recipes/salmon-con-soya")
    assert response.status_code == 204
    assert (await _status(client))["pending_count"] == 0


async def test_publishing_a_draft_is_pending(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _post(client, _recipe(ingredient_ids, status="draft"))
    await _patch(client, "salmon-con-soya", {"status": "published"})
    assert await _kinds(client) == {"salmon-con-soya": ["recipe_published"]}


async def test_editing_and_unpublishing_a_published_recipe_is_pending(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _published_recipe(client, ingredient_ids)
    await _patch(client, "salmon-con-soya", {"title": "Salmón glaseado"})
    await _patch(client, "salmon-con-soya", {"status": "draft"})
    # Editing it again as a draft adds nothing.
    await _patch(client, "salmon-con-soya", {"servings": 4})
    data = await _status(client)
    assert data["pending_count"] == 1
    item = data["pending"][0]
    assert item["kinds"] == ["recipe_created", "recipe_updated", "recipe_unpublished"]
    assert item["title"] == "Salmón glaseado"


async def test_a_deleted_published_recipe_stays_in_the_summary(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    recipe = await _published_recipe(client, ingredient_ids)
    response = await client.delete("/recipes/salmon-con-soya")
    assert response.status_code == 204
    data = await _status(client)
    assert data["pending_recipe_ids"] == [recipe["id"]]
    item = data["pending"][0]
    assert item["deleted"] is True
    assert item["title"] == "Salmón con soya"
    assert item["kinds"][-1] == "recipe_deleted"


async def test_editing_an_ingredient_of_a_published_recipe_is_pending(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _published_recipe(client, ingredient_ids)
    await _post(
        client,
        _recipe(
            ingredient_ids,
            slug="borrador-con-ajo",
            title="Borrador con ajo",
            status="draft",
        ),
    )
    response = await client.patch(f"/ingredients/{ingredient_ids['ajo']}", json={"kcal": 150})
    assert response.status_code == 200, response.text
    pending = (await _status(client))["pending"]
    # Only the published recipe: the draft does not reach the public site.
    assert [item["slug"] for item in pending] == ["salmon-con-soya"]
    assert pending[0]["kinds"] == ["recipe_created", "ingredient_updated"]
    assert pending[0]["ingredient_names"] == ["ajo"]


async def test_ingredients_without_published_recipes_are_not_pending(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _post(client, _recipe(ingredient_ids, status="draft"))
    response = await client.patch(f"/ingredients/{ingredient_ids['ajo']}", json={"kcal": 150})
    assert response.status_code == 200, response.text
    response = await client.post(
        "/ingredients",
        json={**GARLIC, "name": "comino", "aliases": []},
    )
    assert response.status_code == 201, response.text
    assert (await _status(client))["pending_count"] == 0


# --- Publishing -----------------------------------------------------------------------------


async def test_publish_launches_the_site_deploy(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int], github: respx.MockRouter
) -> None:
    await _published_recipe(client, ingredient_ids)
    dispatch = github.post(DISPATCH).mock(return_value=_dispatched())

    response = await client.post("/admin/publish")

    assert response.status_code == 202, response.text
    assert response.json()["status"] == "queued"
    assert response.json()["html_url"] == RUN_HTML
    request = dispatch.calls.last.request
    assert request.headers["authorization"] == "Bearer old-token"
    assert json.loads(request.content) == {
        "ref": "main",
        "inputs": {"deploy_web": "true", "site_only": "true"},
        "return_run_details": True,
    }
    # Pressing the button does not clear anything: only a successful deploy does.
    github.get(RUN).mock(return_value=_run("queued"))
    data = await _status(client)
    assert data["pending_count"] == 1
    assert data["last_run"]["status"] == "queued"


async def test_publish_is_off_locally(
    client: httpx.AsyncClient, settings: Settings, ingredient_ids: dict[str, int]
) -> None:
    settings.publish_enabled = False
    await _published_recipe(client, ingredient_ids)
    response = await client.post("/admin/publish")
    assert response.status_code == 409
    assert "En local no se despliega" in response.json()["detail"]
    data = await _status(client)
    assert data["enabled"] is False
    assert data["pending_count"] == 1


async def test_publish_with_nothing_pending_is_refused(
    client: httpx.AsyncClient, github: respx.MockRouter
) -> None:
    dispatch = github.post(DISPATCH).mock(return_value=_dispatched())
    response = await client.post("/admin/publish")
    assert response.status_code == 409
    assert not dispatch.called


async def test_publish_while_a_deploy_runs_is_refused(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int], github: respx.MockRouter
) -> None:
    await _published_recipe(client, ingredient_ids)
    dispatch = github.post(DISPATCH).mock(return_value=_dispatched())
    github.get(RUN).mock(return_value=_run("in_progress"))
    assert (await client.post("/admin/publish")).status_code == 202

    response = await client.post("/admin/publish")

    assert response.status_code == 409
    assert "en curso" in response.json()["detail"]
    assert dispatch.call_count == 1


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (httpx.Response(500), "no está disponible"),
        (httpx.Response(403), "permiso"),
        (httpx.Response(404), "no encontró"),
        (httpx.Response(422), "422"),
        (httpx.ConnectError("refused"), "No se pudo contactar"),
        (httpx.ReadTimeout("slow"), "tardó demasiado"),
    ],
)
async def test_github_failure_keeps_the_pending_changes(
    client: httpx.AsyncClient,
    ingredient_ids: dict[str, int],
    github: respx.MockRouter,
    answer: httpx.Response | Exception,
    message: str,
) -> None:
    await _published_recipe(client, ingredient_ids)
    route = github.post(DISPATCH)
    if isinstance(answer, Exception):
        route.mock(side_effect=answer)
    else:
        route.mock(return_value=answer)

    response = await client.post("/admin/publish")

    assert response.status_code == 502
    assert message in response.json()["detail"]
    data = await _status(client)
    assert data["pending_count"] == 1
    assert data["last_run"] is None


async def test_a_401_reads_the_token_from_ssm_again_and_retries(
    client: httpx.AsyncClient,
    ingredient_ids: dict[str, int],
    github: respx.MockRouter,
    ssm: FakeSsm,
) -> None:
    await _published_recipe(client, ingredient_ids)
    ssm.value = "rotated-token"

    def answer(request: httpx.Request) -> httpx.Response:
        if request.headers["authorization"] == "Bearer rotated-token":
            return _dispatched()
        return httpx.Response(401, json={"message": "Bad credentials"})

    dispatch = github.post(DISPATCH).mock(side_effect=answer)

    response = await client.post("/admin/publish")

    assert response.status_code == 202, response.text
    assert dispatch.call_count == 2
    assert ssm.reads == 1
    # The new token is kept: the next call uses it straight away.
    run = github.get(RUN).mock(return_value=_run("queued"))
    await _status(client)
    assert run.calls.last.request.headers["authorization"] == "Bearer rotated-token"
    assert ssm.reads == 1


async def test_a_401_with_the_reread_token_is_an_invalid_token(
    client: httpx.AsyncClient,
    ingredient_ids: dict[str, int],
    github: respx.MockRouter,
    ssm: FakeSsm,
) -> None:
    await _published_recipe(client, ingredient_ids)
    dispatch = github.post(DISPATCH).mock(return_value=httpx.Response(401))

    response = await client.post("/admin/publish")

    assert response.status_code == 502
    assert "inválido o expiró" in response.json()["detail"]
    # Read again only once, and tried twice in all.
    assert ssm.reads == 1
    assert dispatch.call_count == 2
    assert (await _status(client))["pending_count"] == 1


async def test_a_401_while_following_the_run_also_rereads_the_token(
    client: httpx.AsyncClient,
    ingredient_ids: dict[str, int],
    github: respx.MockRouter,
    ssm: FakeSsm,
) -> None:
    await _published_recipe(client, ingredient_ids)
    github.post(DISPATCH).mock(return_value=_dispatched())
    assert (await client.post("/admin/publish")).status_code == 202
    ssm.value = "rotated-token"
    github.get(RUN).mock(
        side_effect=lambda request: (
            _run("in_progress")
            if request.headers["authorization"] == "Bearer rotated-token"
            else httpx.Response(401)
        )
    )

    data = await _status(client)

    assert data["github_error"] is None
    assert data["last_run"]["status"] == "in_progress"
    assert ssm.reads == 1


# --- Following the deploy -------------------------------------------------------------------


async def _launch(client: httpx.AsyncClient, github: respx.MockRouter) -> None:
    github.post(DISPATCH).mock(return_value=_dispatched())
    response = await client.post("/admin/publish")
    assert response.status_code == 202, response.text


async def test_pending_changes_stay_while_the_deploy_runs(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int], github: respx.MockRouter
) -> None:
    await _published_recipe(client, ingredient_ids)
    await _launch(client, github)
    github.get(RUN).mock(return_value=_run("in_progress"))

    data = await _status(client)

    assert data["last_run"]["status"] == "in_progress"
    assert data["pending_count"] == 1


async def test_a_successful_deploy_clears_what_it_published_only(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int], github: respx.MockRouter
) -> None:
    await _published_recipe(client, ingredient_ids)
    await _launch(client, github)
    # Saved while the site was building: it may not be in this deploy, so it stays.
    await _post(client, _recipe(ingredient_ids, slug="otra-receta", title="Otra receta"))
    github.get(RUN).mock(return_value=_run("completed", "success"))
    github.get(JOBS).mock(return_value=_jobs("success"))

    data = await _status(client)

    assert data["last_run"]["status"] == "succeeded"
    assert data["last_run"]["conclusion"] == "success"
    assert data["last_run"]["finished_at"] is not None
    assert [item["slug"] for item in data["pending"]] == ["otra-receta"]
    # A finished run is not asked about again.
    calls = github.calls.call_count
    await _status(client)
    assert github.calls.call_count == calls


@pytest.mark.parametrize(
    ("run_conclusion", "jobs", "expected"),
    [
        ("failure", _jobs("failure"), "failure"),
        ("cancelled", _jobs("cancelled"), "cancelled"),
        # The run succeeded but the site was not deployed: not a success.
        ("success", _jobs("skipped"), "skipped"),
        ("success", _jobs("success", name="Some other job"), "success"),
    ],
)
async def test_a_failed_deploy_keeps_the_pending_changes(
    client: httpx.AsyncClient,
    ingredient_ids: dict[str, int],
    github: respx.MockRouter,
    run_conclusion: str,
    jobs: httpx.Response,
    expected: str,
) -> None:
    await _published_recipe(client, ingredient_ids)
    await _launch(client, github)
    github.get(RUN).mock(return_value=_run("completed", run_conclusion))
    github.get(JOBS).mock(return_value=jobs)

    data = await _status(client)

    assert data["last_run"]["status"] == "failed"
    assert data["last_run"]["conclusion"] == expected
    assert data["last_run"]["html_url"] == RUN_HTML
    assert data["pending_count"] == 1


async def test_github_down_while_following_shows_the_last_known_state(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int], github: respx.MockRouter
) -> None:
    await _published_recipe(client, ingredient_ids)
    await _launch(client, github)
    github.get(RUN).mock(return_value=httpx.Response(503))

    data = await _status(client)

    assert data["last_run"]["status"] == "queued"
    assert "no está disponible" in data["github_error"]
    assert data["pending_count"] == 1


async def test_a_new_deploy_can_be_launched_after_a_failed_one(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int], github: respx.MockRouter
) -> None:
    await _published_recipe(client, ingredient_ids)
    await _launch(client, github)
    github.get(RUN).mock(return_value=_run("completed", "failure"))
    github.get(JOBS).mock(return_value=_jobs("failure"))
    await _status(client)

    github.post(DISPATCH).mock(
        return_value=httpx.Response(
            200,
            json={"workflow_run_id": RUN_ID + 1, "run_url": RUN, "html_url": RUN_HTML + "1"},
        )
    )
    response = await client.post("/admin/publish")
    assert response.status_code == 202, response.text


def test_github_actions_variables_do_not_change_the_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Every GitHub Actions job sets these; CI once launched ".../workflows/CI/dispatches".
    monkeypatch.setenv("GITHUB_WORKFLOW", "CI")
    monkeypatch.setenv("GITHUB_REF", "refs/pull/22/merge")
    monkeypatch.setenv("GITHUB_REPOSITORY", "someone/else")
    monkeypatch.setenv("GITHUB_API_URL", "https://github.example/api")
    settings = Settings()
    assert settings.publish_workflow == "ci.yml"
    assert settings.publish_ref == "main"
    assert settings.publish_repository == "smol-ivan/smol-ivan-recipes"
    assert settings.publish_github_api_url == "https://api.github.com"


# --- The workflow it launches ---------------------------------------------------------------


def test_ci_workflow_has_the_inputs_and_the_job_the_api_relies_on() -> None:
    text = CI_YML.read_text()
    for name in ("deploy_web:", "site_only:"):
        assert name in text
    assert f"name: {DEPLOY_WEB_JOB}" in text
