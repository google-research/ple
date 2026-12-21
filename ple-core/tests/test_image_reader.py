import io

import pytest
from PIL import Image

from ple_core import readers


def make_image(fmt="PNG", size=(600, 400)):
    buffer = io.BytesIO()

    Image.new(
        "RGB", size, "white"
    ).save(buffer, format=fmt)

    return buffer.getvalue()


@pytest.mark.parametrize(
    "fmt, extension",
    [
        ("PNG", "png"),
        ("JPEG", "jpg"),
        ("BMP", "bmp"),
        ("TIFF", "tiff"),
        ("WEBP", "webp"),
        ("GIF", "gif"),
    ]
)
def test_image_reader_formats(
    monkeypatch, fmt, extension
):
    monkeypatch.setattr(
        readers,
        "_ocr_image",
        lambda data: "Engineering inspection record"
    )

    data = make_image(fmt)

    doc = readers.parse_bytes(
        f"inspection.{extension}", data
    )

    assert doc.kind == "image"
    assert "Engineering inspection record" in doc.text
    assert "600 x 400" in doc.note


def test_image_reader_empty_ocr(monkeypatch):
    monkeypatch.setattr(
        readers,
        "_ocr_image",
        lambda data: ""
    )

    doc = readers.parse_bytes(
        "blank.png", make_image()
    )

    assert doc.kind == "image"
    assert doc.text == ""
    assert "No OCR text extracted" in doc.note


def test_image_reader_ocr_failure(monkeypatch):
    def fail(data):
        raise RuntimeError("OCR unavailable")

    monkeypatch.setattr(
        readers, "_ocr_image", fail
    )

    doc = readers.parse_bytes(
        "inspection.png", make_image()
    )

    assert doc.kind == "image"
    assert "OCR unavailable" in doc.note


def test_image_reader_corrupted_image():
    doc = readers.parse_bytes(
        "broken.png",
        b"invalid image content"
    )

    assert doc.kind == "binary"
    assert doc.note


def test_image_reader_multiple_frames(monkeypatch):
    buffer = io.BytesIO()

    first = Image.new(
        "RGB", (600, 400), "white"
    )

    second = Image.new(
        "RGB", (600, 400), "black"
    )

    first.save(
        buffer,
        format="TIFF",
        save_all=True,
        append_images=[second]
    )

    results = iter([
        "First inspection record",
        "Second inspection record"
    ])

    monkeypatch.setattr(
        readers,
        "_ocr_image",
        lambda data: next(results)
    )

    doc = readers.parse_bytes(
        "report.tiff",
        buffer.getvalue()
    )

    assert doc.kind == "image"
    assert "First inspection record" in doc.text
    assert "Second inspection record" in doc.text

def test_large_image_resized_ocr(monkeypatch):
    from ple_core.readers import image_reader

    monkeypatch.setattr(
        image_reader, "MAX_IMAGE_PIXELS", 100
    )

    monkeypatch.setattr(
        image_reader, "MAX_OVERVIEW_SIDE", 128
    )

    seen_sizes = []

    def fake_ocr(data):
        with Image.open(io.BytesIO(data)) as img:
            seen_sizes.append(img.size)

        return "Equipment schedule"

    monkeypatch.setattr(
        readers, "_ocr_image", fake_ocr
    )

    doc = readers.parse_bytes(
        "large.png", make_image()
    )

    assert doc.kind == "image"
    assert "Equipment schedule" in doc.text
    assert "resized" in doc.note
    assert len(seen_sizes) == 1
    assert max(seen_sizes[0]) <= 128


def test_image_reader_tiled_ocr(monkeypatch):
    from ple_core.readers import image_reader

    monkeypatch.setattr(
        image_reader, "TILE_SIZE", 256
    )

    monkeypatch.setattr(
        image_reader, "TILE_OVERLAP", 32
    )

    calls = []

    def fake_ocr(data):
        calls.append(data)
        return "Engineering label"

    doc = image_reader.parse_image(
        "large.png",
        make_image(),
        ocr=fake_ocr,
        mode="tiles"
    )

    assert doc.kind == "image"
    assert len(calls) == 6
    assert "Tile 1" in doc.text
    assert "Tile 6" in doc.text
    assert "Tiled OCR" in doc.note


def test_image_reader_tile_budget(monkeypatch):
    from ple_core.readers import image_reader

    monkeypatch.setattr(
        image_reader, "TILE_SIZE", 256
    )

    monkeypatch.setattr(
        image_reader, "TILE_OVERLAP", 32
    )

    monkeypatch.setattr(
        image_reader, "MAX_TILED_CALLS", 2
    )

    calls = []

    def fake_ocr(data):
        calls.append(data)
        return "Overview text"

    doc = image_reader.parse_image(
        "large.png",
        make_image(),
        ocr=fake_ocr,
        mode="tiles"
    )

    assert doc.kind == "image"
    assert len(calls) == 1
    assert "Overview text" in doc.text
    assert "Tile budget exceeded" in doc.note


def test_image_reader_decoded_safety_limit(
    monkeypatch
):
    from ple_core.readers import image_reader

    monkeypatch.setattr(
        image_reader, "MAX_DECODE_PIXELS", 100
    )

    calls = []

    def fake_ocr(data):
        calls.append(data)
        return "Unexpected text"

    monkeypatch.setattr(
        readers, "_ocr_image", fake_ocr
    )

    doc = readers.parse_bytes(
        "oversized.png", make_image()
    )

    assert doc.kind == "image"
    assert doc.text == ""
    assert not calls
    assert "safety limit" in doc.note