"""Shared test helpers and synthetic media generators (no network)."""

from __future__ import annotations

import struct
import zlib
from typing import Any


def _chunk(chunk_type: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + chunk_type
        + data
        + struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
    )


def make_png(width: int = 320, height: int = 240, rgb: tuple[int, int, int] = (12, 107, 106)) -> bytes:
    """Build a valid, decodable RGB PNG without external libraries."""
    raw = bytearray()
    row = bytes([0]) + bytes(rgb) * width
    for _ in range(height):
        raw.extend(row)
    signature = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), 6)
    return signature + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def make_gif(width: int = 8, height: int = 8) -> bytes:
    """Build a valid, decodable GIF using Pillow."""
    from io import BytesIO

    from PIL import Image

    image = Image.new("P", (width, height), color=1)
    image.putpalette([0, 0, 0, 12, 107, 106] + [0, 0, 0] * 254)
    buffer = BytesIO()
    image.save(buffer, format="GIF")
    return buffer.getvalue()


class SimpleUpload:
    def __init__(self, data: bytes, name: str = "image.png", content_type: str = "image/png") -> None:
        self._data = data
        self.name = name
        self.content_type = content_type
        self._pos = 0

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            result = self._data[self._pos :]
            self._pos = len(self._data)
            return result
        result = self._data[self._pos : self._pos + size]
        self._pos += len(result)
        return result

    def seek(self, position: int) -> int:
        self._pos = position
        return self._pos


def catalog_fixtures(owner: Any) -> dict[str, Any]:
    """Create a reusable product type, category tree, and attributes."""
    from apps.l2.catalog import services
    from apps.l2.catalog.models import Category, ProductType

    product_type = ProductType.objects.filter(code="shrimp").first()
    if product_type is None:
        product_type = services.create_product_type(
            actor=owner, code="shrimp", name="Shrimp", description="Caridina and Neocaridina shrimp"
        )
    root = Category.objects.filter(public_id__isnull=False).filter(
        translations__language_code="fa", translations__slug="shrimp-root"
    ).first()
    if root is None:
        root = services.create_category(
            actor=owner,
            product_type=product_type,
            sort_order=1,
            is_active=True,
            translations={
                "fa": {
                    "name": "میگوها",
                    "slug": "shrimp-root",
                    "description": "دسته میگوهای آکواریومی",
                },
                "en": {
                    "name": "Shrimp",
                    "slug": "shrimp-root",
                    "description": "Aquarium shrimp category",
                },
            },
        )
    child = Category.objects.filter(
        translations__language_code="fa", translations__slug="caridina"
    ).first()
    if child is None:
        child = services.create_category(
            actor=owner,
            parent=root,
            product_type=product_type,
            sort_order=1,
            is_active=True,
            translations={
                "fa": {"name": "کاردینا", "slug": "caridina", "description": "میگوهای کاردینا"},
                "en": {"name": "Caridina", "slug": "caridina", "description": "Caridina shrimp"},
            },
        )
    return {"product_type": product_type, "root": root, "child": child}
