"""Apply edits to copies of upright source pixels and original Unicode captions."""

from dataclasses import dataclass
from io import BytesIO
from itertools import combinations
from math import ceil, floor

from PIL import Image, ImageChops, ImageFilter

from app.contracts import Action, Analysis, BoundingBox, Post, TextSpan
from app.contracts.evidence import unique
from app.extraction.images import MAX_BYTES, CleanImage, preprocess
from app.intervention.solver import compatible

Pixels = tuple[int, int, int, int]


def pixels(box: BoundingBox, size: tuple[int, int], *, retain: bool = False) -> Pixels:
    """Round masks outward and retained crops inward in the original coordinate space."""
    box = BoundingBox.model_validate(box)
    w, h = size
    low, high = (ceil, floor) if retain else (floor, ceil)
    # Snap only float noise from normalized integer coordinates.
    left, top = low(round(box.x * w, 9)), low(round(box.y * h, 9))
    right = high(round((box.x + box.width) * w, 9))
    bottom = high(round((box.y + box.height) * h, 9))
    if not (0 <= left < right <= w and 0 <= top < bottom <= h):
        raise ValueError("empty or invalid pixel region")
    return left, top, right, bottom


def padded(box: BoundingBox, size: tuple[int, int]) -> Pixels:
    x, y, right, bottom = pixels(box, size)
    margin = max(4, ceil(min(right - x, bottom - y) * 0.3))
    return (
        max(0, x - margin),
        max(0, y - margin),
        min(size[0], right + margin),
        min(size[1], bottom + margin),
    )


def encode(image: Image.Image) -> bytes:
    output = BytesIO()
    flat = Image.new("RGB", image.size)
    flat.paste(image)
    flat.save(output, format="PNG")
    if output.tell() > MAX_BYTES:
        raise ValueError("export exceeds image limit")
    return output.getvalue()


def edit_image(
    data: bytes,
    image_ref: str,
    blurs: list[BoundingBox],
    crop: BoundingBox | None = None,
) -> bytes:
    source = preprocess(data, image_ref)
    with Image.open(BytesIO(source.png)) as original:
        edited = original.copy()
        keep = (
            pixels(crop, original.size, retain=True) if crop else (0, 0, *original.size)
        )
        if crop and keep == (0, 0, *original.size):
            raise ValueError("crop does not change the image")
        for box in sorted(blurs, key=lambda b: (b.y, b.x, b.height, b.width)):
            x, y, right, bottom = pixels(box, original.size)
            if not (
                keep[0] <= x < right <= keep[2] and keep[1] <= y < bottom <= keep[3]
            ):
                raise ValueError("crop conflicts with blur")
            area = padded(box, original.size)
            radius = max(8, min(right - x, bottom - y) * 0.8)
            blurred = edited.crop(area).filter(ImageFilter.GaussianBlur(radius))
            edited.paste(blurred, area)
        for box in blurs:
            core = pixels(box, original.size)
            if not ImageChops.difference(
                original.crop(core), edited.crop(core)
            ).getbbox():
                raise ValueError("target pixels unchanged")
        return encode(edited.crop(keep))


def edited_region(
    png: bytes, box: BoundingBox, size: tuple[int, int], crop: BoundingBox | None
) -> CleanImage:
    """Project a padded original mask into the retained, unscaled output."""
    left, top, right, bottom = (
        pixels(crop, size, retain=True) if crop else (0, 0, *size)
    )
    x, y, r, b = padded(box, size)
    with Image.open(BytesIO(png)) as result:
        if result.size != (right - left, bottom - top):
            raise ValueError("unexpected edited dimensions")
        region = result.crop(
            (
                max(x, left) - left,
                max(y, top) - top,
                min(r, right) - left,
                min(b, bottom) - top,
            )
        )
        return CleanImage(encode(region), region.width, region.height, False)


def edit_caption(caption: str, spans: list[TextSpan]) -> str:
    end = len(caption)
    for span in sorted(spans, key=lambda s: s.start, reverse=True):
        span = TextSpan.model_validate(span)
        if span.end > end:
            raise ValueError("overlapping or out-of-bounds spans")
        caption = caption[: span.start] + caption[span.end :]
        end = span.start
    return caption


@dataclass(frozen=True)
class EditedSet:
    posts: list[Post]
    images: dict[str, bytes]


def apply(
    before: Analysis, images: dict[str, bytes], actions: list[Action]
) -> EditedSet:
    """Validate original evidence references before any edit. No in-place changes."""
    actions = [Action.model_validate(a) for a in actions]
    unique((a.id for a in actions), "action")
    if before.run_status != "complete" or not actions:
        raise ValueError("edits require a complete baseline and actions")
    if any(not compatible(a, b) for a, b in combinations(actions, 2)):
        raise ValueError("incompatible edits")
    sources = {p.id: p for p in before.posts}
    evidence = {o.id: o for c in before.clues if not c.dismissed for o in c.occurrences}
    for action in actions:
        if action.post_id not in sources:
            raise ValueError("unknown post")
        for oid in action.occurrence_ids:
            occurrence = evidence.get(oid)
            if occurrence is None or occurrence.post_id != action.post_id:
                raise ValueError("stale occurrence")
            if action.span:
                span = occurrence.span
                if (
                    not span
                    or not (
                        action.span.start <= span.start < span.end <= action.span.end
                    )
                    or span.slice(sources[action.post_id].caption)
                    != occurrence.evidence_text
                ):
                    raise ValueError("stale caption target")
            if action.box:
                region, box = occurrence.box, action.box
                if not region:
                    raise ValueError("expected image evidence")
                if action.kind == "blur":
                    covered = (
                        box.x <= region.x
                        and box.y <= region.y
                        and region.x + region.width <= box.x + box.width
                        and region.y + region.height <= box.y + box.height
                    )
                else:
                    covered = (
                        region.x + region.width <= box.x
                        or region.y + region.height <= box.y
                        or box.x + box.width <= region.x
                        or box.y + box.height <= region.y
                    )
                if not covered:
                    raise ValueError("edit misses evidence")

    posts, output = [], {}
    for original in before.posts:
        edits = [a for a in actions if a.post_id == original.id]
        if any(a.kind == "remove_post" for a in edits):
            continue
        post = original.model_copy()
        data = images.get(post.image_ref)
        if not data:
            raise ValueError("missing original")
        post.caption = edit_caption(post.caption, [a.span for a in edits if a.span])
        blurs = [a.box for a in edits if a.kind == "blur"]
        crop = next((a.box for a in edits if a.kind == "crop"), None)
        if blurs or crop:
            data = edit_image(data, post.image_ref, blurs, crop)
            post.image_ref = f"{post.id}-edited.png"
        if post.image_ref in output and output[post.image_ref] != data:
            raise ValueError("conflicting output references")
        output[post.image_ref] = data
        posts.append(post)
    return EditedSet(posts, output)
