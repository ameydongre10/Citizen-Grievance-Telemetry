"""Tests for uploaded photo validation, size limit, re-encoding, and EXIF stripping."""

import io
from pathlib import Path

import pytest
from fastapi import status
from PIL import Image

from app.errors import AppError
from app.services.media import sanitize_and_store_photo


def _make_jpeg_with_exif() -> bytes:
    img = Image.new("RGB", (64, 64), color=(15, 118, 110))
    exif = Image.Exif()
    exif[271] = "TestCameraMaker"  # Make
    exif[272] = "TestPhoneModel"  # Model
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def test_photo_validates_reencodes_strips_exif_and_uses_random_name(tmp_path: Path) -> None:
    """Valid JPEG is re-encoded, EXIF tags are stripped, and stored with random name."""
    raw = _make_jpeg_with_exif()
    with Image.open(io.BytesIO(raw)) as before_img:
        assert len(before_img.getexif()) >= 2

    filename = sanitize_and_store_photo(raw, upload_dir=tmp_path)
    saved_path = tmp_path / filename
    assert saved_path.exists()
    assert filename.endswith(".jpg")
    assert len(filename) == 36  # 32 hex + ".jpg"

    with Image.open(saved_path) as after_img:
        assert after_img.format == "JPEG"
        assert len(after_img.getexif()) == 0


def test_spoofed_non_image_rejected(tmp_path: Path) -> None:
    """Fake .jpg containing HTML/text bytes is rejected."""
    with pytest.raises(AppError) as exc_info:
        sanitize_and_store_photo(b"<script>alert(1)</script>", upload_dir=tmp_path)
    assert exc_info.value.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert exc_info.value.code == "INVALID_IMAGE"


def test_oversized_photo_rejected(tmp_path: Path) -> None:
    """Photos larger than 8 MB are rejected with 413."""
    oversized = b"x" * (8 * 1024 * 1024 + 1)
    with pytest.raises(AppError) as exc_info:
        sanitize_and_store_photo(oversized, upload_dir=tmp_path)
    assert exc_info.value.status_code == status.HTTP_413_CONTENT_TOO_LARGE
    assert exc_info.value.code == "PHOTO_TOO_LARGE"
