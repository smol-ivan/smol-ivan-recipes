"""GitHub Actions client for publishing the site (D96, D98).

Three calls, all on this repository's ci.yml:

- launch it (``workflow_dispatch`` on ``main``) and get the id and URL of the new run back
  (``return_run_details``, available since February 2026);
- read a run, to know whether it is still queued, running or completed;
- list a run's jobs, to read the conclusion of the site deploy job itself.

The token is a fine-grained PAT. It comes from SSM at cold start, like the other secrets; if
GitHub answers 401, the client reads the parameter again once, ignoring that cache, and retries:
rotating the token is only putting the new value in SSM.

Every failure becomes a :class:`GitHubError` with a message in Spanish, shown as is in /admin.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from app.aws_params import read_parameter
from app.config import Settings

logger = logging.getLogger(__name__)

API_VERSION = "2022-11-28"


class GitHubError(Exception):
    """GitHub could not be reached, or refused or failed the call."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class GitHubTokenInvalid(GitHubError):
    """GitHub answered 401 even with the token read again from SSM."""

    def __init__(self) -> None:
        super().__init__(
            "GitHub rechazó el token: es inválido o expiró. Crea uno nuevo y ponlo en SSM "
            "(pasos en el README)."
        )


@dataclass(frozen=True)
class RunRef:
    id: int
    html_url: str


@dataclass(frozen=True)
class RunState:
    # queued, in_progress, completed, waiting, requested or pending.
    status: str
    conclusion: str | None
    html_url: str | None


@dataclass(frozen=True)
class JobState:
    name: str
    status: str
    conclusion: str | None


class TokenSource:
    """The current token, and a way to read it again from SSM after a 401.

    One per process (see :func:`token_source`), so a token read again replaces the old one for
    the requests that follow.
    """

    def __init__(
        self,
        token: str | None,
        parameter_name: str | None,
        loader: Callable[[str], str] = read_parameter,
    ) -> None:
        self._token = token
        self._parameter_name = parameter_name
        self._loader = loader

    @property
    def token(self) -> str | None:
        return self._token

    @property
    def can_reload(self) -> bool:
        return self._parameter_name is not None

    async def reload(self) -> None:
        """Read the token from SSM again. Raises GitHubError if SSM cannot be read."""
        assert self._parameter_name is not None
        try:
            self._token = await asyncio.to_thread(self._loader, self._parameter_name)
        except Exception as error:
            logger.exception("Could not read the GitHub token from SSM again")
            raise GitHubError("No se pudo leer el token de GitHub de SSM.") from error


_token_sources: dict[tuple[str | None, str | None], TokenSource] = {}


def token_source(settings: Settings) -> TokenSource:
    token = (
        settings.github_dispatch_token.get_secret_value()
        if settings.github_dispatch_token
        else None
    )
    key = (token, settings.github_dispatch_token_ssm_parameter)
    if key not in _token_sources:
        _token_sources[key] = TokenSource(token, settings.github_dispatch_token_ssm_parameter)
    return _token_sources[key]


class GitHubActions:
    def __init__(
        self,
        settings: Settings,
        tokens: TokenSource,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        api_url = settings.publish_github_api_url.rstrip("/")
        self._repo_url = f"{api_url}/repos/{settings.publish_repository}"
        self._workflow = settings.publish_workflow
        self._ref = settings.publish_ref
        self._timeout_s = settings.publish_timeout_s
        self._tokens = tokens
        self._transport = transport

    async def dispatch(self, inputs: dict[str, str]) -> RunRef:
        """Launch the workflow on the configured ref and return the run it created."""
        response = await self._request(
            "POST",
            f"/actions/workflows/{self._workflow}/dispatches",
            json={"ref": self._ref, "inputs": inputs, "return_run_details": True},
        )
        data = _json(response) if response.status_code == 200 else None
        run_id = data.get("workflow_run_id") if isinstance(data, dict) else None
        html_url = data.get("html_url") if isinstance(data, dict) else None
        if not isinstance(run_id, int) or not isinstance(html_url, str):
            raise GitHubError(
                "GitHub lanzó el deploy pero no devolvió el id del run: revisa GitHub Actions."
            )
        return RunRef(id=run_id, html_url=html_url)

    async def run(self, run_id: int) -> RunState:
        data = _json(await self._request("GET", f"/actions/runs/{run_id}"))
        if not isinstance(data, dict) or not isinstance(data.get("status"), str):
            raise GitHubError("GitHub mandó una respuesta inesperada sobre el run.")
        return RunState(
            status=data["status"],
            conclusion=data.get("conclusion"),
            html_url=data.get("html_url"),
        )

    async def jobs(self, run_id: int) -> list[JobState]:
        data = _json(await self._request("GET", f"/actions/runs/{run_id}/jobs?per_page=100"))
        items = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise GitHubError("GitHub mandó una respuesta inesperada sobre los jobs del run.")
        return [
            JobState(name=job["name"], status=job["status"], conclusion=job.get("conclusion"))
            for job in items
            if isinstance(job, dict) and isinstance(job.get("name"), str)
        ]

    async def _request(
        self, method: str, path: str, json: dict[str, Any] | None = None
    ) -> httpx.Response:
        if not self._tokens.token and not self._tokens.can_reload:
            raise GitHubError("Falta el token de GitHub (GITHUB_DISPATCH_TOKEN).")
        if not self._tokens.token:
            await self._tokens.reload()
        response = await self._send(method, path, json)
        if response.status_code == 401 and self._tokens.can_reload:
            # The token may have been rotated in SSM after this process read it.
            logger.info("GitHub answered 401: reading the token from SSM again")
            await self._tokens.reload()
            response = await self._send(method, path, json)
        _raise_for_status(response)
        return response

    async def _send(self, method: str, path: str, json: dict[str, Any] | None) -> httpx.Response:
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._tokens.token}",
            "X-GitHub-Api-Version": API_VERSION,
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_s, transport=self._transport
            ) as client:
                return await client.request(
                    method, self._repo_url + path, json=json, headers=headers
                )
        except httpx.TimeoutException as error:
            raise GitHubError("GitHub tardó demasiado en responder. Intenta de nuevo.") from error
        except httpx.HTTPError as error:
            raise GitHubError("No se pudo contactar a GitHub. Intenta de nuevo.") from error


def _raise_for_status(response: httpx.Response) -> None:
    status = response.status_code
    if status < 300:
        return
    logger.warning("GitHub answered %s: %s", status, response.text[:500])
    if status == 401:
        raise GitHubTokenInvalid
    if status == 403 or status == 429:
        if response.headers.get("x-ratelimit-remaining") == "0" or status == 429:
            raise GitHubError("Se agotó el límite de llamadas a GitHub. Espera unos minutos.")
        raise GitHubError(
            "GitHub negó el permiso: el token necesita Actions: read and write sobre el repo."
        )
    if status == 404:
        raise GitHubError(
            "GitHub no encontró el repositorio o el workflow: revisa que el token tenga acceso "
            "al repo."
        )
    if status == 422:
        raise GitHubError(
            "GitHub rechazó la petición del deploy (422): revisa los inputs de ci.yml."
        )
    if status >= 500:
        raise GitHubError("GitHub no está disponible ahora. Intenta más tarde.")
    raise GitHubError(f"GitHub respondió con un código inesperado ({status}).")


def _json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError as error:
        raise GitHubError("GitHub mandó una respuesta que no es JSON.") from error
