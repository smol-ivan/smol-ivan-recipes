import asyncio
import logging
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.config import Settings, get_settings
from app.db import SessionDep
from app.ingest.bedrock import IngestError, extract_recipe, get_bedrock_client
from app.ingest.images import ImageRejected, PreparedImage, prepare_image
from app.ingest.matching import Catalog, match_line
from app.repositories import ingredients as ingredients_repo
from app.repositories import recipes as recipes_repo
from app.schemas.ingest import IngestProposal, LineStatus, ProposedNote, ProposedStep
from app.slugs import slugify

if TYPE_CHECKING:
    from mypy_boto3_bedrock_runtime import BedrockRuntimeClient

logger = logging.getLogger(__name__)

router = APIRouter(tags=["ingest"])

_MAX_URL_LENGTH = 500

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_413_CONTENT_TOO_LARGE: {"description": "An image or the text is too large."},
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "description": "Neither text nor images, too many images, or a file that is not an image."
    },
    status.HTTP_502_BAD_GATEWAY: {
        "description": "Bedrock failed, or the model did not return a valid recipe."
    },
    status.HTTP_504_GATEWAY_TIMEOUT: {"description": "The model took too long to answer."},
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
    text = _blank_to_none(text)
    source_url = _blank_to_none(source_url)
    uploads = [upload for upload in images or [] if upload.filename or upload.size]

    if source_url is not None and (
        len(source_url) > _MAX_URL_LENGTH or not source_url.startswith(("http://", "https://"))
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail="source_url must be an http(s) URL"
        )
    if text is None and not uploads:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Send some text or at least one image"
        )
    if text is not None and len(text) > settings.ingest_max_text_chars:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"The text is longer than {settings.ingest_max_text_chars} characters",
        )
    if len(uploads) > settings.ingest_max_images:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"At most {settings.ingest_max_images} images",
        )

    prepared = await _prepare_images(uploads, settings)

    try:
        extraction = await asyncio.wait_for(
            extract_recipe(client, settings, text=text, images=prepared),
            timeout=settings.ingest_timeout_s + 5,
        )
    except TimeoutError as error:
        raise HTTPException(
            status.HTTP_504_GATEWAY_TIMEOUT, detail="The model took too long to answer"
        ) from error
    except IngestError as error:
        raise HTTPException(
            status.HTTP_504_GATEWAY_TIMEOUT if error.timeout else status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error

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
    )


async def _prepare_images(uploads: list[UploadFile], settings: Settings) -> list[PreparedImage]:
    prepared: list[PreparedImage] = []
    for upload in uploads:
        name = upload.filename or "image"
        # Read one byte past the limit: enough to know it is too large without loading it all.
        raw = await upload.read(settings.ingest_max_image_bytes + 1)
        try:
            prepared.append(
                await asyncio.to_thread(
                    prepare_image,
                    raw,
                    name=name,
                    max_bytes=settings.ingest_max_image_bytes,
                    max_side=settings.ingest_image_max_side,
                )
            )
        except ImageRejected as error:
            code = (
                status.HTTP_413_CONTENT_TOO_LARGE
                if error.too_large
                else status.HTTP_422_UNPROCESSABLE_CONTENT
            )
            raise HTTPException(code, detail=str(error)) from error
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
