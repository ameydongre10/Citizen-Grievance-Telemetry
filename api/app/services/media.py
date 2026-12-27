"""Uploaded photo validation, re-encoding, EXIF stripping, and storage."""

import io
import tempfile
import uuid
from pathlib import Path

from fastapi import UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig
from app.errors import AppError

ALLOWED_IMAGE_FORMATS: dict[str, tuple[str, str]] = {
    "JPEG": ("JPEG", "jpg"),
    "PNG": ("PNG", "png"),
    "WEBP": ("WEBP", "webp"),
}


def resolve_writable_upload_dir(configured_dir: str | Path) -> Path:
    """Ensure upload_dir is writable, falling back to temp dir on read-only paths."""
    candidate = Path(configured_dir)
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        return candidate.resolve()
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "civic_uploads"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback.resolve()


def sanitize_and_store_photo(
    raw_bytes: bytes,
    *,
    upload_dir: str | Path,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> str:
    """Validate real image bytes, enforce max size, strip EXIF, re-encode, and save.

    Returns the generated random relative filename stored under upload_dir.
    """
    if len(raw_bytes) == 0:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="EMPTY_PHOTO",
            message="Uploaded photo is empty",
            fields={"photo": "Select a non-empty image file"},
        )
    if len(raw_bytes) > config.max_photo_bytes:
        raise AppError(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            code="PHOTO_TOO_LARGE",
            message="Photo exceeds the 8 MB maximum size limit",
            fields={"photo": "Maximum allowed size is 8 MB"},
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as verify_img:
            detected_format = (verify_img.format or "").upper()
            verify_img.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_IMAGE",
            message="Uploaded file is not a valid JPEG, PNG, or WEBP image",
            fields={"photo": "Upload a valid JPEG, PNG, or WEBP image"},
        ) from exc

    if detected_format not in ALLOWED_IMAGE_FORMATS:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="UNSUPPORTED_IMAGE_TYPE",
            message="Unsupported image format; allowed formats are JPEG, PNG, and WEBP",
            fields={"photo": f"Unsupported format {detected_format or 'unknown'}"},
        )

    pil_format, ext = ALLOWED_IMAGE_FORMATS[detected_format]

    with Image.open(io.BytesIO(raw_bytes)) as src_img:
        transposed = ImageOps.exif_transpose(src_img)
        if pil_format == "JPEG" and transposed.mode not in ("RGB", "L"):
            clean_img = transposed.convert("RGB")
        elif pil_format == "PNG" and transposed.mode not in ("RGB", "RGBA", "L", "LA"):
            clean_img = transposed.convert("RGBA")
        else:
            clean_img = transposed.copy()

        # Re-encode without EXIF or ancillary metadata
        reencoded = clean_img.copy()
        reencoded.info.clear()
        out_buf = io.BytesIO()
        save_kwargs: dict[str, object] = {"format": pil_format}
        if pil_format == "JPEG":
            save_kwargs["quality"] = 85
            save_kwargs["optimize"] = True
        elif pil_format == "WEBP":
            save_kwargs["quality"] = 85
        reencoded.save(out_buf, **save_kwargs)

    target_dir = resolve_writable_upload_dir(upload_dir)
    filename = f"{uuid.uuid4().hex}.{ext}"
    (target_dir / filename).write_bytes(out_buf.getvalue())
    return filename


async def read_and_store_upload(
    upload: UploadFile,
    *,
    upload_dir: str | Path,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> str:
    """Read an UploadFile bounded by max_photo_bytes + 1 and store sanitized image."""
    max_read = config.max_photo_bytes + 1
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(min(1024 * 1024, max_read - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
        if total >= max_read:
            raise AppError(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                code="PHOTO_TOO_LARGE",
                message="Photo exceeds the 8 MB maximum size limit",
                fields={"photo": "Maximum allowed size is 8 MB"},
            )
    return sanitize_and_store_photo(
        b"".join(chunks), upload_dir=upload_dir, config=config
    )
