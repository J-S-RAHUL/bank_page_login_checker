"""Upload validation helpers for image safety and path sanitization."""

from io import BytesIO
import re

from PIL import Image, UnidentifiedImageError

ALLOWED_FORMATS = {"PNG", "JPEG"}
ALLOWED_CONTENT_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "application/octet-stream",
    "",
    None,
}
BANK_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,49}$")
MAX_IMAGE_PIXELS = 25_000_000


class UploadValidationError(ValueError):
    """Raised when an uploaded file or bank identifier fails safety checks."""


def validate_image_upload(
    raw_bytes: bytes,
    max_bytes: int = 5 * 1024 * 1024,
    content_type: str | None = None,
) -> tuple[Image.Image, str]:
    """Validate that raw_bytes is a real PNG or JPEG under max_bytes."""
    if not raw_bytes:
        raise UploadValidationError("Uploaded file is empty.")
    if len(raw_bytes) > max_bytes:
        mb = round(max_bytes / (1024 * 1024), 1)
        raise UploadValidationError(f"File is too large. Maximum size is {mb} MB.")

    normalized_ct = (content_type or "").split(";")[0].strip().lower()
    if normalized_ct not in ALLOWED_CONTENT_TYPES:
        raise UploadValidationError("Only PNG or JPEG images are accepted.")

    old_max_pixels = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(BytesIO(raw_bytes)) as probe:
            img_format = (probe.format or "").upper()
            if img_format not in ALLOWED_FORMATS:
                raise UploadValidationError("Only real PNG or JPEG images are accepted.")
            probe.verify()

        with Image.open(BytesIO(raw_bytes)) as decoded:
            decoded.load()
            if decoded.width <= 0 or decoded.height <= 0:
                raise UploadValidationError("Image has invalid dimensions.")
            rgb = decoded.convert("RGB")
            return rgb, img_format
    except UploadValidationError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise UploadValidationError("Uploaded file is not a valid PNG or JPEG image.") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = old_max_pixels


def validate_bank_slug(raw_name: str) -> str:
    """Validate and normalize a bank name used for filenames and lookups."""
    slug = (raw_name or "").strip().lower().replace(" ", "-")
    if not BANK_SLUG_RE.match(slug):
        raise UploadValidationError(
            "Bank name must be 1-50 characters using only letters, numbers, hyphens, or underscores."
        )
    return slug
