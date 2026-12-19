"""Validate and shrink the screenshots before they are sent to the model.

The files are decoded with Pillow (the declared content type is not trusted), limited in size,
reduced to a maximum side and re-encoded as JPEG, which also drops their metadata. They are
kept in memory only: nothing is written to disk or to S3 (D50).
"""

import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

# Bedrock rejects images over 3.75 MB; stay under it.
_MAX_SENT_BYTES = 3_700_000
_ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
_MAX_PIXELS = 60_000_000

Image.MAX_IMAGE_PIXELS = _MAX_PIXELS


class ImageRejected(ValueError):
    """An uploaded image cannot be used. ``too_large`` tells a size problem from a type one."""

    def __init__(self, message: str, *, too_large: bool = False) -> None:
        super().__init__(message)
        self.too_large = too_large


@dataclass(frozen=True)
class PreparedImage:
    format: str
    data: bytes
    # What it was before being shrunk (after the EXIF rotation), kept for the attempt log.
    original_bytes: int
    original_width: int
    original_height: int
    width: int
    height: int

    def summary(self) -> dict[str, int]:
        """Sizes only, never the pixels: this is what an ingest attempt records."""
        return {
            "original_bytes": self.original_bytes,
            "original_width": self.original_width,
            "original_height": self.original_height,
            "sent_bytes": len(self.data),
            "sent_width": self.width,
            "sent_height": self.height,
        }


def prepare_image(raw: bytes, *, name: str, max_bytes: int, max_side: int) -> PreparedImage:
    """Check ``raw`` is a JPEG, PNG or WebP of at most ``max_bytes``, and shrink it."""
    if len(raw) > max_bytes:
        raise ImageRejected(
            f"Image {name!r} is larger than {max_bytes // (1024 * 1024)} MB", too_large=True
        )
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in _ALLOWED_FORMATS:
                raise ImageRejected(f"Image {name!r} must be a JPEG, PNG or WebP file")
            image.load()
            prepared = ImageOps.exif_transpose(image)
    except Image.DecompressionBombError as error:
        raise ImageRejected(f"Image {name!r} has too many pixels", too_large=True) from error
    except (UnidentifiedImageError, OSError, SyntaxError) as error:
        raise ImageRejected(f"Image {name!r} is not a valid JPEG, PNG or WebP file") from error

    if prepared.mode in ("RGBA", "LA", "P"):
        rgba = prepared.convert("RGBA")
        background = Image.new("RGB", rgba.size, "white")
        background.paste(rgba, mask=rgba.getchannel("A"))
        prepared = background
    elif prepared.mode != "RGB":
        prepared = prepared.convert("RGB")

    original_width, original_height = prepared.size
    prepared.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    for quality in (85, 70, 55, 40):
        buffer = io.BytesIO()
        prepared.save(buffer, format="JPEG", quality=quality, optimize=True)
        if buffer.tell() <= _MAX_SENT_BYTES:
            return PreparedImage(
                format="jpeg",
                data=buffer.getvalue(),
                original_bytes=len(raw),
                original_width=original_width,
                original_height=original_height,
                width=prepared.width,
                height=prepared.height,
            )
    raise ImageRejected(f"Image {name!r} is too large even after shrinking", too_large=True)
