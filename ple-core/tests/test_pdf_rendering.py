import io

import pytest
from PIL import Image
from reportlab.pdfgen import canvas

from ple_core.readers.pdf_reader import (
    render_pdf_page,
    MAX_RENDER_PIXELS,
    MAX_RENDER_SIDE,
)


def make_pdf(width=612, height=792):
    buffer = io.BytesIO()

    pdf = canvas.Canvas(
        buffer,
        pagesize=(width, height),
    )

    pdf.drawString(
        50,
        height - 50,
        "Engineering inspection report",
    )

    pdf.showPage()
    pdf.save()

    return buffer.getvalue()


def test_pdf_render_png():

    data = make_pdf()

    rendered = render_pdf_page(data, 0)

    assert isinstance(rendered, bytes)

    with Image.open(io.BytesIO(rendered)) as image:

        assert image.format == "PNG"
        assert image.width > 0
        assert image.height > 0


def test_pdf_render_large_page():

    data = make_pdf(5000, 4000)

    rendered = render_pdf_page(data, 0)

    with Image.open(io.BytesIO(rendered)) as image:

        assert (
            image.width * image.height
            <= MAX_RENDER_PIXELS
        )

        assert max(image.size) <= MAX_RENDER_SIDE


@pytest.mark.parametrize("page_index", [-1, 1])
def test_pdf_render_invalid_index(page_index):

    data = make_pdf()

    with pytest.raises(IndexError):
        render_pdf_page(data, page_index)


from ple_core import readers
from ple_core.readers import pdf_reader


def make_vector_pdf(page_count=1):

    buffer = io.BytesIO()

    pdf = canvas.Canvas(buffer)

    for _ in range(page_count):

        pdf.rect(50, 50, 200, 100)

        pdf.showPage()

    pdf.save()

    return buffer.getvalue()


def test_pdf_rendered_ocr_fallback(monkeypatch):

    monkeypatch.setattr(
        readers,
        "_ocr_image",
        lambda data: "Pressure applied: 127.5 psig",
    )

    doc = readers.parse_bytes(
        "vector.pdf",
        make_vector_pdf(),
    )

    assert doc.kind == "pdf"
    assert "127.5 psig" in doc.text
    assert "[OCR: rendered page]" in doc.text
    assert "Full-page rendering" in doc.note


def test_native_pdf_skips_rendering(monkeypatch):

    calls = []

    def fake_render(*args, **kwargs):

        calls.append(1)

        raise RuntimeError(
            "Rendering should not be called"
        )

    monkeypatch.setattr(
        pdf_reader,
        "render_pdf_page",
        fake_render,
    )

    doc = readers.parse_bytes(
        "native.pdf",
        make_pdf(),
    )

    assert doc.kind == "pdf"
    assert "Engineering inspection report" in doc.text
    assert not calls


def test_pdf_render_failure_does_not_crash(monkeypatch):

    def broken_render(*args, **kwargs):

        raise RuntimeError("Rendering failed")

    monkeypatch.setattr(
        pdf_reader,
        "render_pdf_page",
        broken_render,
    )

    doc = readers.parse_bytes(
        "vector.pdf",
        make_vector_pdf(),
    )

    assert doc.kind == "pdf"
    assert doc.pages == 1
    assert "Rendering failed" in doc.note


def test_pdf_ocr_document_budget(monkeypatch):

    calls = []

    def fake_ocr(data):

        calls.append(1)

        return "Extracted engineering content"

    monkeypatch.setattr(
        readers,
        "MAX_PDF_OCR_CALLS",
        2,
    )

    monkeypatch.setattr(
        readers,
        "_ocr_image",
        fake_ocr,
    )

    doc = readers.parse_bytes(
        "multiple.pdf",
        make_vector_pdf(page_count=4),
    )

    assert doc.kind == "pdf"
    assert doc.pages == 4
    assert len(calls) == 2
    assert "resource limits" in doc.note


def test_pdf_counts_unsuccessful_ocr_attempts(monkeypatch):

    from types import SimpleNamespace

    import pypdf

    image_buffer = io.BytesIO()

    Image.new(
        "RGB",
        (
            max(600, readers.MIN_IMAGE_WIDTH),
            max(300, readers.MIN_IMAGE_HEIGHT),
        ),
        "white",
    ).save(image_buffer, format="PNG")

    fake_image = SimpleNamespace(
        name="scan.png",
        data=image_buffer.getvalue(),
    )

    fake_page = SimpleNamespace(
        images=[fake_image] * 5,
        extract_text=lambda: "",
    )

    class FakeReader:

        def __init__(self, stream):

            self.pages = [fake_page]

    calls = []

    def empty_ocr(data):

        calls.append(1)

        return ""

    monkeypatch.setattr(
        pypdf,
        "PdfReader",
        FakeReader,
    )

    monkeypatch.setattr(
        pdf_reader,
        "extract_pdf_tables",
        lambda data, pages: ({}, []),
    )

    monkeypatch.setattr(
        readers,
        "MAX_OCR_IMAGES_PER_PAGE",
        2,
    )

    monkeypatch.setattr(
        readers,
        "_ocr_image",
        empty_ocr,
    )

    doc = readers._pdf(
        "scan.pdf",
        b"fake",
        None,
    )

    assert doc.kind == "pdf"
    assert len(calls) == 2