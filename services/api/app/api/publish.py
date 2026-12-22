"""Publishing the site by hand (D96): continuous delivery, not continuous deployment.

Changes that affect the public pages stay pending until the site is deployed again; the admin
decides when, with ``POST /admin/publish``.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import UNAUTHORIZED, require_user
from app.config import Settings, get_settings
from app.db import SessionDep
from app.publish import service
from app.publish.github import GitHubActions, GitHubError, token_source
from app.repositories import publish as repo
from app.schemas.publish import PendingRecipe, PublishRunRead, PublishStatusRead

router = APIRouter(prefix="/admin/publish", tags=["publish"], dependencies=[Depends(require_user)])

_PUBLISH_ERRORS: dict[int | str, dict[str, Any]] = {
    **UNAUTHORIZED,
    status.HTTP_409_CONFLICT: {
        "description": "Publishing is off (local), nothing is pending, or a deploy is running."
    },
    status.HTTP_502_BAD_GATEWAY: {
        "description": "GitHub could not be reached or refused the call. Nothing is lost: the "
        "changes stay pending."
    },
}


def get_github(settings: Annotated[Settings, Depends(get_settings)]) -> GitHubActions:
    return GitHubActions(settings, token_source(settings))


GitHubDep = Annotated[GitHubActions, Depends(get_github)]


@router.post(
    "",
    response_model=PublishRunRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_PUBLISH_ERRORS,
)
async def publish(
    session: SessionDep,
    github: GitHubDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> PublishRunRead:
    """Launch the site deploy of ci.yml on main (deploy_web, site_only). The pending changes are
    cleared only when that deploy succeeds (see ``GET /admin/publish/status``)."""
    if not settings.publish_enabled:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="En local no se despliega (PUBLISH_ENABLED=false)."
        )
    try:
        run = await service.publish(session, github)
    except service.PublishConflict as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=error.message) from error
    except GitHubError as error:
        await session.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=error.message) from error
    return PublishRunRead.model_validate(run)


@router.get("/status", response_model=PublishStatusRead, responses=UNAUTHORIZED)
async def publish_status(
    session: SessionDep,
    github: GitHubDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> PublishStatusRead:
    """Pending changes grouped by recipe, and the last deploy. While that deploy is queued or
    running, GitHub is asked about it; when it succeeds, the changes it published are cleared."""
    run = await repo.latest_run(session)
    github_error = None
    if settings.publish_enabled and run is not None and service.is_active(run):
        try:
            await service.sync_run(session, github, run)
        except GitHubError as error:
            await session.rollback()
            github_error = error.message
            run = await repo.latest_run(session)
    pending = await repo.pending_recipes(session)
    return PublishStatusRead(
        enabled=settings.publish_enabled,
        pending_count=len(pending),
        pending=[PendingRecipe.model_validate(item) for item in pending],
        pending_recipe_ids=[item.recipe_id for item in pending],
        last_run=PublishRunRead.model_validate(run) if run else None,
        github_error=github_error,
    )
