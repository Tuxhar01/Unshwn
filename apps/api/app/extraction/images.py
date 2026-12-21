"""Validate untrusted bytes and expose only upright, metadata-free pixels."""

import io
import warnings
from dataclasses import dataclass
from pathlib import Path

from PIL import ExifTags, Image, ImageOps

MAX_BYTES = 5_000_000
MAX_PIXELS = 16_000_000
MAX_EDGE = 8192


class InvalidImage(ValueError):
    pass


@dataclass(frozen=True)
class CleanImage:
    png: bytes
    width: int
    height: int
    gps_present: bool


def preprocess(data: bytes, image_ref: str) -> CleanImage:
    if not data or len(data) > MAX_BYTES:
        raise InvalidImage("invalid image size")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        kind, extensions = "PNG", {".png"}
    elif data.startswith(b"\xff\xd8\xff"):
        kind, extensions = "JPEG", {".jpg", ".jpeg"}
    else:
        raise InvalidImage("unsupported signature")
    suffix = Path(image_ref).suffix.lower()
    if suffix and suffix not in extensions:
        raise InvalidImage("file extension disagrees with signature")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=[kind]) as probe:
                if (
                    max(probe.size) > MAX_EDGE
                    or probe.width * probe.height > MAX_PIXELS
                    or getattr(probe, "is_animated", False)
                ):
                    raise InvalidImage("unsafe dimensions or multiple frames")
                probe.verify()

            with Image.open(io.BytesIO(data), formats=[kind]) as image:
                image.load()
                gps = ExifTags.IFD.GPSInfo in image.getexif()
                ImageOps.exif_transpose(image, in_place=True)
                # Composite transparency onto white so hidden RGB cannot reach a provider.
                clean = Image.new("RGB", image.size, "white")
                if image.has_transparency_data:
                    rgba = image.convert("RGBA")
                    clean.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    clean.paste(image.convert("RGB"))
                output = io.BytesIO()
                clean.save(output, format="PNG")
                return CleanImage(output.getvalue(), clean.width, clean.height, gps)
    except InvalidImage:
        raise
    except (
        OSError,
        SyntaxError,
        ValueError,
        TypeError,
        OverflowError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise InvalidImage("image decoding failed") from None
