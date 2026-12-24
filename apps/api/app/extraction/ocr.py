"""Tesseract TSV, with no temporary images or persisted OCR transcripts."""

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from time import perf_counter
from typing import Literal

from PIL import Image, ImageOps

from app.contracts import BoundingBox

from .images import CleanImage

MIN_CONFIDENCE = 60
DUPLICATE_IOU = 0.45
INVERTED_LINE_OFFSET = 1000


class OcrError(Exception):
    pass


@dataclass(frozen=True)
class Word:
    text: str
    box: BoundingBox
    line: tuple[int, int, int]


@dataclass(frozen=True)
class OcrResult:
    status: Literal["ok", "empty", "low_quality"]
    words: tuple[Word, ...]


def executable() -> str | None:
    if configured := os.getenv("TESSERACT_CMD"):
        return shutil.which(configured)
    if found := shutil.which("tesseract"):
        return found
    for folder in (
        Path(sys.prefix) / "tesseract",
        Path(os.getenv("ProgramFiles", "C:/Program Files")) / "Tesseract-OCR",
    ):
        path = folder / "tesseract.exe"
        if path.is_file():
            return str(path)
    return None


def parse_tsv(tsv: str, width: int, height: int) -> OcrResult:
    lines = tsv.splitlines()
    if not lines or lines[0].split("\t") != (
        [
            "level",
            "page_num",
            "block_num",
            "par_num",
            "line_num",
            "word_num",
            "left",
            "top",
            "width",
            "height",
            "conf",
            "text",
        ]
    ):
        raise OcrError("ocr_invalid_output")
    words = []
    discarded = False
    for row in lines[1:]:
        fields = row.split("\t", 11)
        if len(fields) != 12:
            raise OcrError("ocr_invalid_output")
        if fields[0] != "5" or not fields[11].strip():
            continue
        try:
            block, paragraph, line = map(int, fields[2:5])
            x, y, w, h = map(int, fields[6:10])
            if not 0 <= x < x + w <= width or not 0 <= y < y + h <= height:
                raise ValueError
            if not MIN_CONFIDENCE <= float(fields[10]) <= 100:
                discarded = True
                continue
            box = BoundingBox(
                x=x / width, y=y / height, width=w / width, height=h / height
            )
        except ValueError:
            raise OcrError("ocr_invalid_output") from None
        words.append(Word(fields[11].strip(), box, (block, paragraph, line)))
    if words:
        return OcrResult("ok", tuple(words))
    return OcrResult("low_quality" if discarded else "empty", ())


def _iou(a: BoundingBox, b: BoundingBox) -> float:
    ax2, ay2 = a.x + a.width, a.y + a.height
    bx2, by2 = b.x + b.width, b.y + b.height
    ix = max(0.0, min(ax2, bx2) - max(a.x, b.x))
    iy = max(0.0, min(ay2, by2) - max(a.y, b.y))
    inter = ix * iy
    if inter <= 0:
        return 0.0
    union = a.width * a.height + b.width * b.height - inter
    return inter / union if union > 0 else 0.0


def _merge_words(primary: OcrResult, secondary: OcrResult) -> OcrResult:
    """Merge non-overlapping light-on-dark words while keeping primary detections."""
    merged = list(primary.words)
    for word in secondary.words:
        if any(_iou(word.box, existing.box) >= DUPLICATE_IOU for existing in merged):
            continue
        merged.append(
            Word(
                word.text,
                word.box,
                (word.line[0] + INVERTED_LINE_OFFSET, word.line[1], word.line[2]),
            )
        )
    if merged:
        return OcrResult("ok", tuple(merged))
    # Never let noise on the secondary inverted pass downgrade a clean empty image.
    return primary


def _invert_png(png: bytes) -> bytes:
    with Image.open(BytesIO(png)) as img:
        inverted = ImageOps.invert(img.convert("L"))
        buf = BytesIO()
        inverted.save(buf, format="PNG")
        return buf.getvalue()


def _run_tsv(
    program: str,
    png: bytes,
    width: int,
    height: int,
    timeout: float,
    *,
    psm: str = "11",
) -> OcrResult:
    result = subprocess.run(
        [program, "stdin", "stdout", "-l", "eng", "--psm", psm, "tsv"],
        input=png,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=min(timeout, 10),
        check=True,
    )
    return parse_tsv(result.stdout.decode("utf-8"), width, height)


def recognize(image: CleanImage, *, timeout: float = 10) -> OcrResult:
    program = executable()
    if not program:
        raise OcrError("ocr_unavailable")
    deadline = perf_counter() + min(timeout, 10)
    try:
        primary = _run_tsv(program, image.png, image.width, image.height, timeout)
    except subprocess.TimeoutExpired:
        raise OcrError("ocr_timeout") from None
    except (OSError, subprocess.CalledProcessError, UnicodeError):
        raise OcrError("ocr_failed") from None

    # Bounded inverted-contrast pass (--psm 6 on inverted grayscale) recovers
    # light-on-dark banner text without altering dark-on-light detections.
    remaining = deadline - perf_counter()
    if remaining < 1.0:
        return primary
    try:
        inverted_png = _invert_png(image.png)
        secondary = _run_tsv(
            program, inverted_png, image.width, image.height, remaining, psm="6"
        )
    except (
        subprocess.TimeoutExpired,
        OSError,
        subprocess.CalledProcessError,
        UnicodeError,
        OcrError,
    ):
        return primary
    return _merge_words(primary, secondary)
