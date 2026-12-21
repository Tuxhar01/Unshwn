import io
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import ExifTags, Image, PngImagePlugin

from app.contracts import BoundingBox
from app.extraction import images, ocr


def encoded(fmt="PNG", **options):
    stream = io.BytesIO()
    image = Image.new("RGB", (30, 20), "blue")
    image.paste("red", (0, 0, 15, 20))
    image.save(stream, fmt, **options)
    return stream.getvalue()


@pytest.mark.parametrize("fmt,suffix", [("PNG", "png"), ("JPEG", "jpg")])
def test_upright_clean_pixels_and_gps_presence_only(fmt, suffix):
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    exif[ExifTags.Base.Artist] = "hidden-author"
    exif[ExifTags.IFD.GPSInfo] = {1: "N", 2: (1, 2, 3)}
    cleaned = images.preprocess(encoded(fmt, exif=exif), f"fixture.{suffix}")
    assert cleaned.gps_present
    assert (cleaned.width, cleaned.height) == (20, 30)
    with Image.open(io.BytesIO(cleaned.png)) as result:
        assert not result.getexif() and not result.info
        assert result.getpixel((10, 4))[0] > 200
        assert result.getpixel((10, 26))[2] > 200
    assert b"hidden-author" not in cleaned.png


def test_png_text_and_hidden_transparent_pixels_are_not_forwarded():
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Comment", "private-note")
    output = io.BytesIO()
    Image.new("RGBA", (10, 10), (1, 2, 3, 0)).save(output, "PNG", pnginfo=metadata)
    cleaned = images.preprocess(output.getvalue(), "a.png")
    assert not cleaned.gps_present and b"private-note" not in cleaned.png
    with Image.open(io.BytesIO(cleaned.png)) as result:
        assert result.getpixel((0, 0)) == (255, 255, 255)


def test_disguised_truncated_oversized_and_unsafe_images(monkeypatch):
    png = encoded()
    for raw, name in [
        (b"GIF89a", "a.png"),
        (b"\xff\xd8\xffpretend", "a.jpg"),
        (png, "a.jpg"),
        (png, "a.exe"),
        (png[:40], "a.png"),
        (encoded("JPEG")[:-50], "b.jpg"),
        (png + bytes(images.MAX_BYTES), "a.png"),
    ]:
        with pytest.raises(images.InvalidImage):
            images.preprocess(raw, name)
    monkeypatch.setattr(images, "MAX_PIXELS", 599)
    with pytest.raises(images.InvalidImage, match="dimensions"):
        images.preprocess(png, "a.png")
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    with pytest.raises(images.InvalidImage, match="decoding"):
        images.preprocess(png, "a.png")


HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
ROW = "5\t1\t1\t2\t3\t1\t10\t20\t30\t40\t92.2\thello\n"


def test_tsv_bounds_confidence_and_empty_results():
    result = ocr.parse_tsv(HEADER + ROW, 100, 200)
    assert result.status == "ok"
    (word,) = result.words
    assert word.text == "hello" and word.line == (1, 2, 3)
    assert word.box == BoundingBox(x=0.1, y=0.1, width=0.3, height=0.2)
    assert ocr.parse_tsv(HEADER, 100, 200).status == "empty"
    low = ocr.parse_tsv(HEADER + ROW.replace("92.2", "5"), 100, 200)
    assert low.status == "low_quality" and not low.words
    for invalid in ("", HEADER + ROW.replace("30", "150"), HEADER + "bad"):
        with pytest.raises(ocr.OcrError, match="invalid_output"):
            ocr.parse_tsv(invalid, 100, 200)


def test_path_override_missing_program_and_ocr_timeout(monkeypatch):
    image = images.preprocess(encoded(), "a.png")
    monkeypatch.setenv("TESSERACT_CMD", str(Path(__file__).with_name("missing.exe")))
    with pytest.raises(ocr.OcrError, match="unavailable"):
        ocr.recognize(image)
    monkeypatch.setattr(ocr, "executable", lambda: "custom path/tesseract.exe")
    run = Mock(side_effect=subprocess.TimeoutExpired("tesseract", 10))
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(ocr.OcrError, match="ocr_timeout"):
        ocr.recognize(image)
    assert run.call_args.args[0][:3] == ["custom path/tesseract.exe", "stdin", "stdout"]
    assert run.call_args.kwargs["input"] == image.png
