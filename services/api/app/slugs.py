"""Slugs for recipe URLs. Pure: no database, no I/O."""

import re
import unicodedata

from app.models.recipe import SLUG_PATTERN

MAX_SLUG_LENGTH = 200
_FALLBACK = "receta"
_SLUG_RE = re.compile(SLUG_PATTERN)


def strip_accents(value: str) -> str:
    """``"Salmón"`` → ``"Salmon"``; also ``ñ`` → ``n``."""
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def slugify(title: str, *, max_length: int = MAX_SLUG_LENGTH) -> str:
    """A slug that satisfies the ``slug_format`` CHECK: lowercase ASCII words joined by ``-``.

    ``"Salmón glaseado"`` → ``"salmon-glaseado"``. A title with no letters or digits gives
    ``"receta"``.
    """
    ascii_title = strip_accents(title).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_title).strip("-")
    slug = slug[:max_length].rstrip("-")
    return slug or _FALLBACK


def with_suffix(slug: str, number: int) -> str:
    """``("salmon", 2)`` → ``"salmon-2"``, shortening ``slug`` so the result still fits."""
    suffix = f"-{number}"
    return slug[: MAX_SLUG_LENGTH - len(suffix)].rstrip("-") + suffix


def is_valid_slug(slug: str) -> bool:
    return len(slug) <= MAX_SLUG_LENGTH and _SLUG_RE.fullmatch(slug) is not None
