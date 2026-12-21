from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import ExifTags, Image, ImageChops

from app.contracts import Action, Analysis, BoundingBox, TextSpan
from app.extraction.__main__ import load_fixture
from app.main import app, create_app
from app.redaction.engine import (
    apply,
    edit_caption,
    edit_image,
    edited_region,
    padded,
    pixels,
)


def box(x, y, width, height):
    return BoundingBox(x=x, y=y, width=width, height=height)


def test_fractional_boundaries_padding_and_inward_crops():
    region = box(0.001, 0.001, 0.998, 0.998)
    assert pixels(region, (100, 100)) == (0, 0, 100, 100)
    assert pixels(region, (100, 100), retain=True) == (1, 1, 99, 99)
    assert padded(box(0, 0.85, 0.05, 0.15), (100, 100)) == (0, 81, 9, 100)
    with pytest.raises(ValueError, match="pixel region"):
        pixels(box(0.1, 0.1, 0.001, 0.01), (100, 100), retain=True)
    with pytest.raises(ValueError):
        pixels(region.model_copy(update={"width": 1.0}), (100, 100))


def test_multiple_masks_precede_crop_in_upright_coordinates_and_strip_metadata():
    image = Image.new("RGB", (100, 150), "white")
    image.paste("black", (25, 50, 75, 100))
    stream = BytesIO()
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    exif[ExifTags.Base.Artist] = "hidden"
    image.save(stream, format="PNG", exif=exif)
    source = stream.getvalue()
    first, second = box(0.28, 0.3, 0.12, 0.2), box(0.60, 0.5, 0.12, 0.2)
    keep = box(0.2, 0.1, 0.6, 0.8)
    result = edit_image(source, "upright.png", [first, second], keep)
    assert result == edit_image(source, "upright.png", [second, first], keep)
    full = edit_image(source, "upright.png", [first, second])
    with Image.open(BytesIO(result)) as out, Image.open(BytesIO(full)) as uncropped:
        assert out.mode == "RGB" and out.size == (90, 80)
        assert not out.info and not out.getexif() and b"hidden" not in result
        assert not ImageChops.difference(
            out, uncropped.crop((30, 10, 120, 90))
        ).getbbox()
        assert (
            0 < out.getpixel((20, 30))[0] < 255 and 0 < out.getpixel((70, 50))[0] < 255
        )
    region = edited_region(result, first, (150, 100), keep)
    assert (region.width, region.height) == (30, 32)
    assert source == stream.getvalue()
    with pytest.raises(ValueError, match="conflicts"):
        edit_image(source, "upright.png", [first], box(0.5, 0, 0.5, 1))
    with pytest.raises(ValueError, match="unchanged"):
        edit_image(source, "upright.png", [box(0, 0, 0.05, 0.05)])


def test_unicode_spans_are_removed_simultaneously_and_never_clamped():
    text = "🎂 A😀 e\u0301 Z"
    spans = [TextSpan(start=2, end=4), TextSpan(start=5, end=7)]
    assert edit_caption(text, spans) == "🎂   Z"
    assert edit_caption(text, spans[::-1]) == "🎂   Z"
    for invalid in [TextSpan(start=3, end=5), TextSpan(start=8, end=11)]:
        with pytest.raises(ValueError):
            edit_caption(text, [*spans, invalid])


def test_caption_removal_post_exclusion_and_reference_checks(proof):
    before = Analysis.model_validate(proof)
    _, images = load_fixture(confirmed=True)
    original = before.model_dump_json()
    date = before.clues[1].occurrences[0]
    edit = Action(
        id="caption",
        kind="caption_edit",
        post_id=date.post_id,
        cost=3,
        occurrence_ids=[date.id],
        span=date.span,
    )
    remove = Action(
        id="exclude",
        kind="remove_post",
        post_id="p1",
        cost=10,
        occurrence_ids=["contact-card"],
    )
    changed = apply(before, images, [edit, remove])
    assert len(changed.posts) == 4 and "card.png" not in changed.images
    assert changed.posts[1].caption == "🎂 I’m Mira. I was born on ."
    assert before.model_dump_json() == original
    blur = Action(
        id="blur",
        kind="blur",
        post_id="p1",
        cost=1,
        occurrence_ids=["contact-card"],
        box=before.clues[0].occurrences[0].box,
    )
    for invalid in (
        [blur, remove],
        [edit, edit],
        [edit.model_copy(update={"occurrence_ids": ["missing"]})],
        [blur.model_copy(update={"box": box(0, 0, 0.1, 0.1)})],
        [edit.model_copy(update={"span": TextSpan(start=0, end=2)})],
    ):
        with pytest.raises(ValueError):
            apply(before, images, invalid)


def test_private_redact_accepts_only_exact_fixture_image_and_validated_geometry():
    _, images = load_fixture(confirmed=True)
    params = {
        "post_id": "p1",
        "kind": "blur",
        "x": 0.12,
        "y": 0.64,
        "width": 0.53,
        "height": 0.08,
        "confirm_fictional": True,
    }
    original = images["card.png"]
    with TestClient(app) as public:
        assert (
            public.post("/redact", params=params, content=original).status_code == 404
        )
    with TestClient(create_app(private=True)) as private:
        response = private.post("/redact", params=params, content=original)
        assert (
            response.status_code == 200
            and response.headers["content-type"] == "image/png"
        )
        assert (
            response.headers["cache-control"] == "no-store"
            and response.content != original
        )
        with Image.open(BytesIO(response.content)) as image:
            assert not image.info and image.size == (1200, 800)
        crop = private.post(
            "/redact",
            params=params | {"kind": "crop", "x": 0, "y": 0, "width": 1, "height": 0.5},
            content=original,
        )
        assert Image.open(BytesIO(crop.content)).size == (1200, 400)
        for bad in [images["cake.png"], original + b"extra", original[:-1], b""]:
            assert (
                private.post("/redact", params=params, content=bad).status_code == 422
            )
        for bad in (
            {"verified": True},
            {"width": 2},
            {"confirm_fictional": False},
            {"post_id": "p2"},
            {"x": "nan"},
        ):
            assert (
                private.post(
                    "/redact", params=params | bad, content=original
                ).status_code
                == 422
            )
