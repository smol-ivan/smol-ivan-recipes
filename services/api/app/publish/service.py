"""Publishing the site: launch the deploy, follow it, and clear what it published (D96, D97).

Follow-up is pull-based: ``GET /admin/publish/status`` asks GitHub about the last run while it
is queued or running. When the run completes, the conclusion that counts is the one of the
site deploy job (a skipped job is not a success). Only a success deletes pending changes, and
only up to the run's ``covers_change_id``: what was saved after the button was pressed stays.
"""

import logging

from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PublishRun
from app.models.enums import PublishStatus
from app.publish.github import GitHubActions
from app.repositories import publish as repo

logger = logging.getLogger(__name__)

# Name of the site deploy job in .github/workflows/ci.yml (tests/test_publish.py checks it).
DEPLOY_WEB_JOB = "Deploy web (prod)"
# Inputs of ci.yml: build and deploy the site only, without migrate and deploy-api.
DISPATCH_INPUTS = {"deploy_web": "true", "site_only": "true"}


class PublishConflict(Exception):
    """Nothing to publish, or a deploy is already queued or running."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def is_active(run: PublishRun | None) -> bool:
    return run is not None and PublishStatus(run.status) in repo.ACTIVE_STATUSES


async def publish(session: AsyncSession, github: GitHubActions) -> PublishRun:
    """Launch a site deploy. A GitHubError leaves everything as it was: no run is recorded and
    no pending change is touched."""
    last = await repo.latest_run(session)
    if is_active(last):
        assert last is not None
        # The run may have ended since the page last asked.
        await sync_run(session, github, last)
        if is_active(last):
            raise PublishConflict("Ya hay un deploy en curso: espera a que termine.")
    covers = await repo.latest_change_id(session)
    if covers is None:
        raise PublishConflict("No hay cambios sin publicar.")

    ref = await github.dispatch(DISPATCH_INPUTS)
    run = PublishRun(
        github_run_id=ref.id,
        html_url=ref.html_url,
        status=PublishStatus.QUEUED,
        covers_change_id=covers,
    )
    session.add(run)
    await session.commit()
    logger.info("Site deploy launched: run %s covers changes up to %s", ref.id, covers)
    return run


async def sync_run(session: AsyncSession, github: GitHubActions, run: PublishRun) -> None:
    """Bring a queued or running deploy up to date with GitHub; on success, clear the pending
    changes it published. Raises GitHubError if GitHub cannot be asked (nothing changes)."""
    if not is_active(run) or run.github_run_id is None:
        return
    state = await github.run(run.github_run_id)
    if state.html_url:
        run.html_url = state.html_url
    if state.status != "completed":
        run.status = (
            PublishStatus.IN_PROGRESS if state.status == "in_progress" else PublishStatus.QUEUED
        )
        await session.commit()
        return

    jobs = await github.jobs(run.github_run_id)
    deploy = next((job for job in jobs if job.name == DEPLOY_WEB_JOB), None)
    run.conclusion = deploy.conclusion if deploy else (state.conclusion or "missing_job")
    run.finished_at = func.now()
    if deploy is not None and deploy.conclusion == "success":
        run.status = PublishStatus.SUCCEEDED
        cleared = await repo.clear_up_to(session, run.covers_change_id)
        logger.info("Site deploy %s succeeded: %s pending change(s) cleared", run.id, cleared)
    else:
        run.status = PublishStatus.FAILED
        logger.warning("Site deploy %s ended as %s", run.id, run.conclusion)
    await session.commit()
    await session.refresh(run)
