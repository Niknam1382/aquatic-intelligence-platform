from __future__ import annotations

import io
import struct
import uuid
import zlib

import pytest
from django.test import Client, override_settings
from PIL import Image, PngImagePlugin

from apps.l0.core.errors import PermissionDeniedError, ValidationError
from apps.l0.media import queries as media_queries
from apps.l0.media import services as media_services
from apps.l0.media.models import MediaAsset, MediaUsage
from apps.l0.media.validation import (
    MediaValidationError,
    inspect_image_bytes,
    normalize_image_bytes,
)
from apps.l2.catalog import services
from apps.l2.catalog.models import Product, ProductImage
from tests.helpers import SimpleUpload, catalog_fixtures, make_gif, make_png


def _png_chunk(chunk_type: bytes, payload: bytes) -> bytes:
    return (
        struct.pack(">I", len(payload))
        + chunk_type
        + payload
        + struct.pack(">I", zlib.crc32(chunk_type + payload) & 0xFFFFFFFF)
    )


def _crafted_png(width: int, height: int) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IEND", b"")


def _pillow_bytes(fmt: str, size: tuple[int, int] = (64, 48)) -> bytes:
    image = Image.new("RGB", size, (12, 107, 106))
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def _draft_product(owner_user, fx, slug="media-product") -> Product:
    return services.create_product(
        actor=owner_user,
        sku="SKU-MEDIA-1",
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {"name": "محصول رسانه", "slug": f"fa-{slug}", "description": "توضیح"},
            "en": {"name": "Media product", "slug": f"en-{slug}", "description": "Description"},
        },
    )


def _attach(owner_user, product, **kwargs) -> ProductImage:
    return services.attach_product_image(
        actor=owner_user,
        product=product,
        uploaded_file=SimpleUpload(make_png(), name="photo.png"),
        alt_fa="عکس میگو",
        alt_en="Shrimp photo",
        **kwargs,
    )


def test_validation_accepts_png_gif_and_rejects_unsafe_or_broken_content():
    mime, ext, width, height = inspect_image_bytes(make_png(40, 30))
    assert (mime, ext, width, height) == ("image/png", "png", 40, 30)
    mime, ext, width, height = inspect_image_bytes(make_gif(8, 8))
    assert (mime, ext, width, height) == ("image/gif", "gif", 8, 8)
    bad_payloads = [
        b"",
        b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
        b"<?xml version='1.0'?><svg></svg>",
        b"<!DOCTYPE html><html><body>x</body></html>",
        b"<html><script>alert(1)</script></html>",
        b"MZ\x90\x00\x03\x00\x00\x00executable",
        b"\x89PNG\r\n\x1a\n" + b"\x00" * 10,
        b"\xff\xd8\xff\xe0short",
        make_gif()[:-1],
        b"RIFF\x00\x00\x00\x00WEBPgarbage",
    ]
    for payload in bad_payloads:
        with pytest.raises(MediaValidationError):
            inspect_image_bytes(payload)


def test_decoding_rejects_truncated_malformed_and_adversarial_images():
    # Every allowed format is actually decoded and must be complete.
    for fmt in ("PNG", "JPEG", "GIF", "WEBP"):
        valid = _pillow_bytes(fmt)
        mime, ext, width, height = inspect_image_bytes(valid)
        assert width == 64 and height == 48
        assert ext in {"png", "jpg", "gif", "webp"}
        assert mime.startswith("image/")
        for cut in (len(valid) // 2, len(valid) - 4):
            with pytest.raises(MediaValidationError):
                inspect_image_bytes(valid[:cut])
    bad_payloads = [
        b"\x89PNG\r\n\x1a\n" + b"not-a-png-chunk",
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01garbage",
        b"GIF89a" + b"\x00" * 3,
        b"RIFF\x10\x00\x00\x00WEBPgarbage",
        b"\x89PNG\r\n\x1a\n<script>alert(1)</script>",
        _pillow_bytes("PNG") + b"<script>alert('polyglot')</script>",
        _pillow_bytes("JPEG") + b"<script>alert('polyglot')</script>",
        _pillow_bytes("GIF") + b"<script>alert('polyglot')</script>",
        _pillow_bytes("WEBP") + b"<script>alert('polyglot')</script>",
    ]
    for payload in bad_payloads:
        with pytest.raises(MediaValidationError):
            inspect_image_bytes(payload)
    # Decompression bombs and excessive dimensions are rejected before pixel decode.
    for width, height in ((5000, 3000), (13000, 10), (100000, 100000)):
        with pytest.raises(MediaValidationError):
            inspect_image_bytes(_crafted_png(width, height))
            normalize_image_bytes(_crafted_png(width, height))


def test_normalization_reencodes_and_removes_metadata():
    image = Image.new("RGB", (32, 24), (120, 40, 20))
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", "SECRET_METADATA_MARKER")
    info.add_text("Author", "hidden-author")
    raw_png = io.BytesIO()
    image.save(raw_png, format="PNG", pnginfo=info)
    raw_png_bytes = raw_png.getvalue()
    assert b"SECRET_METADATA_MARKER" in raw_png_bytes
    normalized, mime, ext, width, height = normalize_image_bytes(raw_png_bytes)
    assert (mime, ext, width, height) == ("image/png", "png", 32, 24)
    assert b"SECRET_METADATA_MARKER" not in normalized
    assert b"hidden-author" not in normalized
    with Image.open(io.BytesIO(normalized)) as decoded:
        assert decoded.format == "PNG"
        assert decoded.size == (32, 24)
        assert "SECRET_METADATA_MARKER" not in str(decoded.info)

    raw_jpeg = io.BytesIO()
    exif = Image.Exif()
    exif[0x010E] = "EXIF_SECRET_MARKER"
    image.save(raw_jpeg, format="JPEG", exif=exif)
    raw_jpeg_bytes = raw_jpeg.getvalue()
    assert b"EXIF_SECRET_MARKER" in raw_jpeg_bytes
    normalized_jpeg, mime, ext, width, height = normalize_image_bytes(raw_jpeg_bytes)
    assert (mime, ext, width, height) == ("image/jpeg", "jpg", 32, 24)
    assert b"EXIF_SECRET_MARKER" not in normalized_jpeg
    with Image.open(io.BytesIO(normalized_jpeg)) as decoded_jpeg:
        assert decoded_jpeg.size == (32, 24)
        assert "EXIF_SECRET_MARKER" not in str(decoded_jpeg.info)


@pytest.mark.django_db
def test_upload_validation_size_limits_safe_filenames_and_audit(owner_user, settings):
    fx = catalog_fixtures(owner_user)
    product = _draft_product(owner_user, fx)
    image = _attach(owner_user, product)
    asset = media_queries.get_asset(image.asset_public_id)
    assert asset is not None
    assert asset.status == MediaAsset.STATUS_READY
    assert asset.mime_type == "image/png"
    assert asset.width == 320 and asset.height == 240
    assert asset.storage_key == f"catalog/{asset.public_id}.png"
    assert ".." not in asset.storage_key
    assert asset.original_filename == "photo.png"
    assert len(asset.checksum) == 64
    assert asset.byte_size > 0
    translations = media_queries.translations_for(asset)
    assert translations["fa"].alt_text == "عکس میگو"
    assert translations["en"].alt_text == "Shrimp photo"
    assert MediaUsage.objects.filter(asset=asset, module="catalog").count() == 1

    # Path traversal filename is reduced to a safe display name; storage key is
    # still generated from the asset UUID.
    trav = services.attach_product_image(
        actor=owner_user,
        product=product,
        uploaded_file=SimpleUpload(make_png(), name="../../etc/passwd.png"),
    )
    trav_asset = media_queries.get_asset(trav.asset_public_id)
    assert trav_asset is not None
    assert trav_asset.original_filename == "passwd.png"
    assert "passwd" not in trav_asset.storage_key

    # Oversized upload rejected with a clear error.
    with override_settings(AIP_MEDIA_MAX_UPLOAD_BYTES=64):
        with pytest.raises(ValidationError) as excinfo:
            _attach(owner_user, product)
        assert "limit" in excinfo.value.message
    # SVG / HTML / executable uploads are rejected regardless of extension.
    for name, payload in (
        ("image.png", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"),
        ("image.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"),
        ("image.png", b"<html><script>alert(1)</script></html>"),
        ("image.png", b"MZ\x90\x00executable"),
        ("image.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 10),
    ):
        with pytest.raises(ValidationError):
            services.attach_product_image(
                actor=owner_user,
                product=product,
                uploaded_file=SimpleUpload(payload, name=name),
            )
    # Empty upload rejected.
    with pytest.raises(ValidationError):
        services.attach_product_image(
            actor=owner_user,
            product=product,
            uploaded_file=SimpleUpload(b"", name="empty.png"),
        )
    assets = MediaAsset.objects.filter(owner_module="catalog")
    assert assets.count() == 2


@pytest.mark.django_db
def test_image_ordering_primary_and_removal_are_deterministic(owner_user):
    fx = catalog_fixtures(owner_user)
    product = _draft_product(owner_user, fx)
    first = _attach(owner_user, product)
    second = _attach(owner_user, product)
    third = _attach(owner_user, product)
    assert first.is_primary is True
    assert [img.pk for img in ProductImage.objects.filter(product=product)] == [
        first.pk,
        second.pk,
        third.pk,
    ]
    assert [first.sort_order, second.sort_order, third.sort_order] == [0, 1, 2]
    # Setting another image primary clears the old primary; only one primary.
    updated = services.update_product_image(
        actor=owner_user,
        image=third,
        is_primary=True,
        sort_order=0,
        alt_fa="متن جایگزین تازه",
    )
    updated.refresh_from_db()
    assert updated.is_primary is True
    assert updated.sort_order == 0
    assert ProductImage.objects.filter(product=product, is_primary=True).count() == 1
    assert ProductImage.objects.get(pk=first.pk).is_primary is False
    asset = media_queries.get_asset(third.asset_public_id)
    assert media_queries.translations_for(asset)["fa"].alt_text == "متن جایگزین تازه"
    assert media_queries.translations_for(asset)["en"].alt_text == "Shrimp photo"
    # Removing the primary promotes the next image deterministically.
    services.remove_product_image(actor=owner_user, image=updated)
    remaining = list(ProductImage.objects.filter(product=product))
    assert len(remaining) == 2
    assert sum(1 for item in remaining if item.is_primary) == 1
    assert remaining[0].is_primary is True
    assert MediaUsage.objects.filter(module="catalog", object_id=product.public_id).count() == 2


@pytest.mark.django_db
def test_public_media_is_isolated_to_published_visible_products(owner_user):
    fx = catalog_fixtures(owner_user)
    product = _draft_product(owner_user, fx)
    image = _attach(owner_user, product)
    url = f"/media/assets/{image.asset_public_id}/"
    client = Client()
    # Draft product media is never public, even though the asset is ready.
    assert client.get(url).status_code == 404
    services.publish_product(actor=owner_user, product=product)
    response = client.get(url)
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Content-Disposition"] == 'inline; filename="asset"'
    assert response.content.startswith(b"\x89PNG")
    # Inactive ancestor hides media.
    services.update_category(actor=owner_user, category=fx["root"], is_active=False)
    assert client.get(url).status_code == 404
    services.update_category(actor=owner_user, category=fx["root"], is_active=True)
    assert client.get(url).status_code == 200
    # Archived product hides media.
    services.archive_product(actor=owner_user, product=product, reason="test")
    assert client.get(url).status_code == 404
    # Unknown UUID and malformed URL are 404.
    assert client.get(f"/media/assets/{uuid.uuid4()}/").status_code == 404
    assert client.get("/media/assets/not-a-uuid/").status_code == 404


@pytest.mark.django_db
def test_media_operations_require_permission_and_reject_archived_products(
    owner_user, customer_user, staff_user, content_editor_user
):
    fx = catalog_fixtures(owner_user)
    product = _draft_product(owner_user, fx)
    image = _attach(owner_user, product)
    for actor in (None, customer_user, staff_user):
        with pytest.raises(PermissionDeniedError):
            _attach(actor, product)
        with pytest.raises(PermissionDeniedError):
            services.update_product_image(actor=actor, image=image, alt_fa="hacked")
        with pytest.raises(PermissionDeniedError):
            services.remove_product_image(actor=actor, image=image)
    # Content editor has catalog.media.manage in the approved role map.
    edited = services.update_product_image(
        actor=content_editor_user, image=image, alt_fa="ویرایش سردبیر"
    )
    assert edited.pk == image.pk
    services.archive_product(actor=owner_user, product=product, reason="archive")
    with pytest.raises(ValidationError):
        services.update_product_image(actor=owner_user, image=image, alt_fa="late")
    with pytest.raises(ValidationError):
        services.remove_product_image(actor=owner_user, image=image)
    with pytest.raises(ValidationError):
        media_services.set_alt_texts(
            media_queries.get_asset(image.asset_public_id), {"fa": {"alt_text": "x"}}
        ) if False else services.attach_product_image(
            actor=owner_user,
            product=product,
            uploaded_file=SimpleUpload(make_png()),
        )
