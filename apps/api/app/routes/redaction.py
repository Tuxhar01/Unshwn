"""Private-only, bounded, in-memory redaction of an approved image."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.contracts import BoundingBox
from app.extraction.__main__ import load_fixture, require_approved
from app.extraction.providers import ProviderError
from app.redaction.engine import edit_image

router = APIRouter()


@router.post(
    "/redact", response_class=Response, responses={200: {"content": {"image/png": {}}}}
)
async def redact(
    request: Request,
    post_id: str,
    kind: Literal["blur", "crop"],
    x: float,
    y: float,
    width: float,
    height: float,
    confirm_fictional: bool,
) -> Response:
    """Accept exact fixture bytes only. A download never authorizes a verification."""
    fields = {"post_id", "kind", "x", "y", "width", "height", "confirm_fictional"}
    params = request.query_params
    if set(params) != fields or len(params.multi_items()) != len(fields):
        raise HTTPException(422, "Invalid selection")
    try:
        box = BoundingBox(x=x, y=y, width=width, height=height)
        batch, images = load_fixture(confirmed=confirm_fictional)
        require_approved(batch, images)
        ref = next((p.image_ref for p in batch.posts if p.id == post_id), None)
        if ref is None:
            raise ValueError("unknown post")
        expected = images[ref]
        # Never retain arbitrary upload bytes or parse multipart temporary files.
        offset = 0
        async for chunk in request.stream():
            if expected[offset : offset + len(chunk)] != chunk:
                raise ValueError("image mismatch")
            offset += len(chunk)
        if offset != len(expected):
            raise ValueError("incomplete image")
        png = await run_in_threadpool(
            edit_image,
            expected,
            ref,
            [box] if kind == "blur" else [],
            box if kind == "crop" else None,
        )
    except (OSError, ProviderError, ValueError):
        raise HTTPException(422, "Invalid fictional input or geometry") from None
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})
