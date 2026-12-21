import asyncio
import logging
from typing import TYPE_CHECKING, Annotated, Any, NoReturn

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import UNAUTHORIZED, require_user
from app.config import Settings, get_settings
from app.db import SessionDep
from app.ingest.attempts import AttemptRecorder, estimated_cost_usd
from app.ingest.bedrock import IngestError, extract_recipe, get_bedrock_client
from app.ingest.images import ImageRejected, PreparedImage, prepare_image
from app.ingest.matching import Catalog, match_line
from app.models import IngestAttempt
from app.repositories import ingredients as ingredients_repo
from app.repositories import recipes as recipes_repo
from app.schemas.ingest import (
    IngestErrorResponse,
    IngestProposal,
    LineStatus,
    ProposedNote,
    ProposedStep,
)
from app.schemas.ingest_attempt import IngestAttemptDetail, IngestAttemptSummary
from app.slugs import slugify

if TYPE_CHECKING:
    from mypy_boto3_bedrock_runtime import BedrockRuntimeClient

logger = logging.getLogger(__name__)

router = APIRouter(tags=["ingest"], dependencies=[Depends(require_user)], responses=UNAUTHORIZED)

_MAX_URL_LENGTH = 500

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_413_CONTENT_TOO_LARGE: {
        "model": IngestErrorResponse,
        "description": "An image or the text is too large.",
    },
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": IngestErrorResponse,
        "description": "Neither text nor images, too many images, or a file that is not an image.",
    },
    status.HTTP_502_BAD_GATEWAY: {
        "model": IngestErrorResponse,
        "description": "Bedrock failed, or the model did not return a valid recipe.",
    },
    status.HTTP_504_GATEWAY_TIMEOUT: {
        "model": IngestErrorResponse,
        "description": "The model took too long to answer.",
    },
}


def get_bedrock(settings: Annotated[Settings, Depends(get_settings)]) -> "BedrockRuntimeClient":
    """The Bedrock client. Tests replace this dependency with a fake."""
    return get_bedrock_client(settings.bedrock_region, settings.ingest_timeout_s)


def _blank_to_none(value: str | None) -> str | None:
    return value.strip() or None if value is not None else None


@router.post(
    "/ingest",
    response_model=IngestProposal,
    status_code=status.HTTP_200_OK,
    responses=_ERRORS,
)
async def ingest_recipe(
    session: SessionDep,
    client: Annotated["BedrockRuntimeClient", Depends(get_bedrock)],
    settings: Annotated[Settings, Depends(get_settings)],
    text: Annotated[
        str | None, Form(description="Pasted text: a description or a comment with the recipe.")
    ] = None,
    source_url: Annotated[
        str | None, Form(description="Where the recipe comes from. It is never fetched.")
    ] = None,
    images: Annotated[
        list[UploadFile] | None,
        File(description="Screenshots (JPEG, PNG or WebP). They are shrunk and not stored."),
    ] = None,
) -> IngestProposal:
    """Read a recipe from text and/or screenshots with Claude on Bedrock and propose it.

    **Nothing is saved**: the response is a proposal to review and then create with
    ``POST /recipes``. Each ingredient is matched with the catalog (``matched``, ``unmatched`` or
    ``unit_missing``); nutrients suggested for unmatched ones are estimates by the model. The
    text and the images are treated as untrusted content.
    """
    recorder = AttemptRecorder(settings.bedrock_model_id)
    text = _blank_to_none(text)
    source_url = _blank_to_none(source_url)
    uploads = [upload for upload in images or [] if upload.filename or upload.size]
    recorder.input_received(text=text, image_count=len(uploads))

    if source_url is not None and (
        len(source_url) > _MAX_URL_LENGTH or not source_url.startswith(("http://", "https://"))
    ):
        await _reject(
            session, recorder, status.HTTP_422_UNPROCESSABLE_CONTENT,
            "source_url must be an http(s) URL",
        )  # fmt: skip
    if text is None and not uploads:
        await _reject(
            session, recorder, status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Send some text or at least one image",
        )  # fmt: skip
    if text is not None and len(text) > settings.ingest_max_text_chars:
        await _reject(
            session, recorder, status.HTTP_413_CONTENT_TOO_LARGE,
            f"The text is longer than {settings.ingest_max_text_chars} characters",
        )  # fmt: skip
    if len(uploads) > settings.ingest_max_images:
        await _reject(
            session, recorder, status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"At most {settings.ingest_max_images} images",
        )  # fmt: skip

    prepared = await _prepare_images(uploads, settings, session, recorder)

    try:
        extraction = await asyncio.wait_for(
            extract_recipe(client, settings, text=text, images=prepared),
            timeout=settings.ingest_timeout_s + 5,
        )
    except TimeoutError:
        recorder.failed("timeout", "The model took too long to answer")
        await recorder.save(session)
        raise HTTPException(status.HTTP_504_GATEWAY_TIMEOUT, detail=recorder.error_body()) from None
    except IngestError as error:
        recorder.model_failed(error)
        await recorder.save(session)
        raise HTTPException(
            status.HTTP_504_GATEWAY_TIMEOUT if error.timeout else status.HTTP_502_BAD_GATEWAY,
            detail=recorder.error_body(),
        ) from error

    recorder.succeeded(extraction)
    await recorder.save(session)

    draft = extraction.draft
    catalog = Catalog(await ingredients_repo.all_ingredients(session))
    lines = [match_line(catalog, line) for line in draft.ingredients]

    wanted = slugify(draft.title)
    slug = await recipes_repo.free_slug(session, wanted)
    warnings = _warnings(lines, slug_changed=slug != wanted, wanted=wanted)

    return IngestProposal(
        source_url=source_url,
        slug=slug,
        title=draft.title,
        description=draft.description,
        category=draft.category,
        role=draft.role,
        servings=draft.servings,
        prep_min=draft.prep_min,
        cook_min=draft.cook_min,
        ingredients=lines,
        steps=[ProposedStep(**step.model_dump()) for step in draft.steps],
        notes=[ProposedNote(**note.model_dump()) for note in draft.notes],
        tags=draft.tags,
        warnings=warnings,
        usage=extraction.usage,
        attempt_id=recorder.attempt_id,
    )


def _summary(row: IngestAttempt) -> dict[str, Any]:
    return {
        "attempt_id": row.attempt_id,
        "created_at": row.created_at,
        "status": row.status,
        "error_reason": row.error_reason,
        "model_id": row.model_id,
        "input_tokens": row.input_tokens,
        "output_tokens": row.output_tokens,
        "estimated_cost_usd": estimated_cost_usd(row.model_id, row.input_tokens, row.output_tokens),
        "duration_ms": row.duration_ms,
    }


@router.get("/ingest/attempts", response_model=list[IngestAttemptSummary])
async def list_attempts(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[IngestAttemptSummary]:
    """The ingest attempts, newest first."""
    rows = await session.scalars(
        select(IngestAttempt)
        .order_by(IngestAttempt.created_at.desc(), IngestAttempt.attempt_id)
        .limit(limit)
        .offset(offset)
    )
    return [IngestAttemptSummary(**_summary(row)) for row in rows]


@router.get(
    "/ingest/attempts/{attempt_id}",
    response_model=IngestAttemptDetail,
    responses={status.HTTP_404_NOT_FOUND: {"description": "No such attempt (or it was pruned)."}},
)
async def get_attempt(attempt_id: str, session: SessionDep) -> IngestAttemptDetail:
    """Everything recorded about one attempt, with the model's raw answer."""
    row = await session.get(IngestAttempt, attempt_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ingest attempt not found")
    return IngestAttemptDetail(
        **_summary(row),
        prompt_version=row.prompt_version,
        stop_reason=row.stop_reason,
        retry_attempts=row.retry_attempts,
        input_summary=row.input_summary,
        error_message=row.error_message,
        error_detail=row.error_detail,
        raw_response=row.raw_response,
    )


async def _reject(
    session: AsyncSession, recorder: AttemptRecorder, code: int, message: str
) -> NoReturn:
    """Record a request that never reached the model, and answer with the attempt id."""
    recorder.failed("bad_input", message)
    await recorder.save(session)
    raise HTTPException(code, detail=recorder.error_body())


async def _prepare_images(
    uploads: list[UploadFile],
    settings: Settings,
    session: AsyncSession,
    recorder: AttemptRecorder,
) -> list[PreparedImage]:
    prepared: list[PreparedImage] = []
    for upload in uploads:
        name = upload.filename or "image"
        # Read one byte past the limit: enough to know it is too large without loading it all.
        raw = await upload.read(settings.ingest_max_image_bytes + 1)
        try:
            image = await asyncio.to_thread(
                prepare_image,
                raw,
                name=name,
                max_bytes=settings.ingest_max_image_bytes,
                max_side=settings.ingest_image_max_side,
            )
        except ImageRejected as error:
            code = (
                status.HTTP_413_CONTENT_TOO_LARGE
                if error.too_large
                else status.HTTP_422_UNPROCESSABLE_CONTENT
            )
            await _reject(session, recorder, code, str(error))
        prepared.append(image)
        recorder.images.append(image.summary())
    return prepared


def _warnings(lines: list[Any], *, slug_changed: bool, wanted: str) -> list[str]:
    warnings: list[str] = []
    if not lines:
        warnings.append("No ingredients were found in the content")
    unmatched = sum(1 for line in lines if line.status == LineStatus.UNMATCHED)
    missing = sum(1 for line in lines if line.status == LineStatus.UNIT_MISSING)
    if unmatched:
        warnings.append(f"{unmatched} ingredient(s) are not in the catalog")
    if missing:
        warnings.append(f"{missing} ingredient(s) have no conversion to grams")
    no_amount = sum(1 for line in lines if line.quantity is None)
    if no_amount:
        warnings.append(
            f"{no_amount} ingredient(s) have no amount: added as optional with a symbolic 1 g"
        )
    if slug_changed:
        warnings.append(f"The slug {wanted!r} is taken; a different one was suggested")
    return warnings
