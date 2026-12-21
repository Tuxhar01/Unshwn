"""Tesseract TSV, with no temporary images or persisted OCR transcripts."""

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.contracts import BoundingBox

from .images import CleanImage

MIN_CONFIDENCE = 60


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


def recognize(image: CleanImage, *, timeout: float = 10) -> OcrResult:
    program = executable()
    if not program:
        raise OcrError("ocr_unavailable")
    try:
        result = subprocess.run(
            [program, "stdin", "stdout", "-l", "eng", "--psm", "11", "tsv"],
            input=image.png,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=min(timeout, 10),
            check=True,
        )
        return parse_tsv(result.stdout.decode("utf-8"), image.width, image.height)
    except subprocess.TimeoutExpired:
        raise OcrError("ocr_timeout") from None
    except (OSError, subprocess.CalledProcessError, UnicodeError):
        raise OcrError("ocr_failed") from None
