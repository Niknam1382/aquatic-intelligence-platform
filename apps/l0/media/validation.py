"""Content validation and safe normalization for uploaded media.

Validation decodes the file with Pillow, not only its header or file name.
SVG, HTML, executables, scripts, unknown formats, malformed files, truncated
images, and decompression bombs are rejected. Accepted images are re-encoded
from decoded pixels so metadata (EXIF/XMP/text chunks) and trailing payloads
are removed.
"""

from __future__ import annotations

import io
import struct
import warnings
from pathlib import PurePosixPath

from PIL import Image, UnidentifiedImageError

MAX_IMAGE_DIMENSION = 12000
MAX_IMAGE_PIXELS = 12_000_000
MAX_ANIMATION_FRAMES = 100
MAX_TOTAL_ANIMATION_PIXELS = 24_000_000

ALLOWED_IMAGES = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
}

_PIL_FORMATS: dict[str, tuple[str, str, str]] = {
    "PNG": ("image/png", "png", "PNG"),
    "JPEG": ("image/jpeg", "jpg", "JPEG"),
    "GIF": ("image/gif", "gif", "GIF"),
    "WEBP": ("image/webp", "webp", "WEBP"),
}

_DANGEROUS_EXTENSIONS = {
    "svg",
    "svgz",
    "html",
    "htm",
    "xhtml",
    "js",
    "mjs",
    "php",
    "phtml",
    "exe",
    "dll",
    "bat",
    "cmd",
    "ps1",
    "sh",
    "py",
    "jar",
}


class MediaValidationError(ValueError):
    """Raised when media content is invalid or unsupported."""


def sanitize_filename(filename: str) -> str:
    """Return a display-only base name; stored names are always generated."""
    raw = str(filename or "upload").replace("\\", "/")
    name = PurePosixPath(raw).name.strip()
    if not name or name in {".", ".."} or ".." in name:
        raise MediaValidationError("Invalid file name")
    if len(name) > 200:
        stem = PurePosixPath(name).stem[:160]
        suffix = PurePosixPath(name).suffix[:16]
        name = f"{stem}{suffix}"
    return name


def _check_dimensions(width: int, height: int) -> None:
    if width <= 0 or height <= 0:
        raise MediaValidationError("Invalid image dimensions")
    if width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
        raise MediaValidationError("Image dimensions exceed the allowed limit")
    if width * height > MAX_IMAGE_PIXELS:
        raise MediaValidationError("Image pixel count exceeds the allowed limit")


def _check_markup(data: bytes) -> None:
    head = data[:512].lower()
    if b"<svg" in head or b"<?xml" in head or b"<!doctype" in head:
        raise MediaValidationError("Markup and SVG uploads are not allowed")
    if data[:2] == b"MZ":
        raise MediaValidationError("Executable uploads are not allowed")


def _open_pillow(data: bytes) -> Image.Image:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data))
            image.load()
            return image
    except MediaValidationError:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
        EOFError,
        MemoryError,
    ) as exc:
        raise MediaValidationError("Unsupported or invalid image content") from exc


def _check_complete_container(fmt: str, data: bytes) -> None:
    """Reject truncated containers or trailing payloads that decoders may tolerate."""
    if fmt == "PNG":
        if len(data) < 12 or data[-12:-8] != b"\x00\x00\x00\x00" or data[-8:-4] != b"IEND":
            raise MediaValidationError("Truncated or trailing PNG data")
    elif fmt == "JPEG":
        if data[-2:] != b"\xff\xd9":
            raise MediaValidationError("Truncated or trailing JPEG data")
    elif fmt == "GIF":
        if data[-1:] != b"\x3b":
            raise MediaValidationError("Truncated or trailing GIF data")
    elif fmt == "WEBP":
        if len(data) < 8:
            raise MediaValidationError("Truncated WebP container")
        riff_size = struct.unpack("<I", data[4:8])[0]
        if riff_size + 8 != len(data):
            raise MediaValidationError("Truncated or trailing WebP data")


def _validate_and_decode(data: bytes) -> tuple[str, Image.Image, list[Image.Image], list[int]]:
    """Decode and validate the image. Return (PIL format, first image, frames, durations)."""
    if not data:
        raise MediaValidationError("Uploaded file is empty")
    _check_markup(data)
    first: Image.Image | None = None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as probe:
                fmt = (probe.format or "").upper()
                if fmt not in _PIL_FORMATS:
                    raise MediaValidationError("Unsupported or invalid image content")
                _check_complete_container(fmt, data)
                width, height = probe.size
                _check_dimensions(width, height)
                probe.verify()
            with Image.open(io.BytesIO(data)) as opened:
                frame_count = getattr(opened, "n_frames", 1)
                if not isinstance(frame_count, int) or frame_count < 1:
                    frame_count = 1
                if frame_count > MAX_ANIMATION_FRAMES:
                    raise MediaValidationError("Animated image has too many frames")
                frames: list[Image.Image] = []
                durations: list[int] = []
                total_pixels = 0
                for index in range(frame_count):
                    opened.seek(index)
                    opened.load()
                    if opened.size != (width, height):
                        raise MediaValidationError("Image frames have invalid dimensions")
                    total_pixels += width * height
                    if total_pixels > MAX_TOTAL_ANIMATION_PIXELS:
                        raise MediaValidationError("Animated image pixel count exceeds the allowed limit")
                    raw_duration = opened.info.get("duration", 100)
                    durations.append(int(raw_duration) if isinstance(raw_duration, (int, float)) else 100)
                    # Rebuild from raw bytes so EXIF/XMP/text metadata is not carried forward.
                    frames.append(
                        Image.frombytes(opened.mode, opened.size, opened.tobytes())
                    )
                first = frames[0]
                return fmt, first, frames, durations
    except MediaValidationError:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
        EOFError,
        MemoryError,
    ) as exc:
        raise MediaValidationError("Unsupported or invalid image content") from exc


def _safe_mode(frame: Image.Image, target: str) -> Image.Image:
    if target == "RGB":
        if frame.mode in {"RGBA", "LA"} or (frame.mode == "P" and "transparency" in frame.info):
            rgba = frame.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.getchannel("A"))
            return background
        return frame.convert("RGB")
    if frame.mode != "RGBA":
        return frame.convert("RGBA")
    return frame


def _encode(fmt: str, frames: list[Image.Image], durations: list[int]) -> bytes:
    output = io.BytesIO()
    animated = len(frames) > 1
    try:
        if fmt == "PNG":
            first = _safe_mode(frames[0], "RGBA" if frames[0].mode in {"RGBA", "LA", "PA"} else "RGB")
            first.save(output, format="PNG", optimize=True)
        elif fmt == "JPEG":
            _safe_mode(frames[0], "RGB").save(output, format="JPEG", quality=90, optimize=True)
        elif fmt == "WEBP":
            encoded_frames = [
                _safe_mode(frame, "RGBA" if frame.mode in {"RGBA", "LA", "PA"} else "RGB")
                for frame in frames
            ]
            if animated:
                encoded_frames[0].save(
                    output,
                    format="WEBP",
                    quality=90,
                    method=4,
                    save_all=True,
                    append_images=encoded_frames[1:],
                    duration=durations,
                    loop=0,
                )
            else:
                encoded_frames[0].save(output, format="WEBP", quality=90, method=4)
        elif fmt == "GIF":
            encoded_frames = [
                frame.convert("RGBA").convert("P", palette=Image.Palette.ADAPTIVE) for frame in frames
            ]
            encoded_frames[0].save(
                output,
                format="GIF",
                optimize=True,
                save_all=animated,
                append_images=encoded_frames[1:] if animated else [],
                duration=durations if animated else None,
                loop=0 if animated else None,
            )
        else:  # pragma: no cover - guarded by _PIL_FORMATS
            raise MediaValidationError("Unsupported or invalid image content")
    except MediaValidationError:
        raise
    except (OSError, ValueError, SyntaxError, MemoryError) as exc:
        raise MediaValidationError("Image could not be re-encoded safely") from exc
    encoded = output.getvalue()
    if not encoded:
        raise MediaValidationError("Image could not be re-encoded safely")
    return encoded


def inspect_image_bytes(data: bytes) -> tuple[str, str, int, int]:
    """Decode and validate image bytes. Return (mime_type, extension, width, height)."""
    fmt, first, _frames, _durations = _validate_and_decode(data)
    mime_type, extension, _ = _PIL_FORMATS[fmt]
    width, height = first.size
    return mime_type, extension, width, height


def normalize_image_bytes(data: bytes) -> tuple[bytes, str, str, int, int]:
    """Validate, decode, strip metadata, and re-encode safely.

    Return (normalized_bytes, mime_type, extension, width, height).
    """
    fmt, first, frames, durations = _validate_and_decode(data)
    normalized = _encode(fmt, frames, durations)
    # Decode the re-encoded output once more so a save bug cannot persist invalid bytes.
    normalized_fmt, normalized_first, _frames, _durations = _validate_and_decode(normalized)
    if normalized_fmt != fmt or normalized_first.size != first.size:
        raise MediaValidationError("Image could not be re-encoded safely")
    mime_type, extension, _ = _PIL_FORMATS[fmt]
    width, height = first.size
    return normalized, mime_type, extension, width, height


# Backward-compatible structural helpers retained for callers/tests that import
# them. Normal uploads use Pillow decoding above, never these header checks.
def _inspect_png(data: bytes) -> tuple[int, int]:
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise MediaValidationError("Invalid PNG signature")
    length = struct.unpack(">I", data[8:12])[0]
    if data[12:16] != b"IHDR" or length != 13:
        raise MediaValidationError("PNG missing IHDR chunk")
    width, height = struct.unpack(">II", data[16:24])
    _check_dimensions(width, height)
    return width, height
