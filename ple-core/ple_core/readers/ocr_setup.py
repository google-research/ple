"""Prepare and verify OCR models for offline execution."""

from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch


REQUIRED_MODELS = (
    "PP-OCRv6_det_small.onnx",
    "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
    "PP-OCRv6_rec_small.onnx",
)


def verify_models() -> Path:
    """Verify that required OCR weights exist in the environment."""

    import rapidocr

    model_dir = (
        Path(rapidocr.__file__).resolve().parent
        / "models"
    )

    print("OCR model directory:", model_dir)

    if not model_dir.is_relative_to(
        Path(sys.prefix).resolve()
    ):
        raise RuntimeError(
            "OCR models are outside the active environment"
        )

    total_size = 0

    for filename in REQUIRED_MODELS:

        path = model_dir / filename

        if not path.is_file() or path.stat().st_size == 0:

            raise RuntimeError(
                f"Required OCR model is missing: {filename}"
            )

        size = path.stat().st_size

        total_size += size

        print(
            f"{filename}: "
            f"{size / 1024**2:.2f} MiB"
        )

    print(
        f"Total model size: "
        f"{total_size / 1024**2:.2f} MiB"
    )

    return model_dir


def smoke_test() -> None:
    """Run actual OCR inference through the production reader."""

    from reportlab.pdfgen import canvas

    from ple_core.readers import (
        _get_ocr_engine,
        _ocr_image,
    )

    from ple_core.readers.pdf_reader import (
        render_pdf_page,
    )

    # Initialize the same engine used by document readers.
    _get_ocr_engine()

    verify_models()

    # Generate a small synthetic engineering document.
    buffer = io.BytesIO()

    pdf = canvas.Canvas(
        buffer,
        pagesize=(612, 180),
    )

    pdf.setFont("Helvetica", 32)

    pdf.drawString(
        30,
        80,
        "Pressure 127.5 psig",
    )

    pdf.showPage()
    pdf.save()

    rendered = render_pdf_page(
        buffer.getvalue(),
        0,
    )

    text = _ocr_image(rendered)

    print("OCR smoke test output:", repr(text))

    if "127.5" not in text:
        raise RuntimeError(
            "OCR smoke test failed"
        )

    print("OCR SMOKE TEST: PASS")


def prepare() -> None:
    """Initialize models while internet access is available."""

    smoke_test()

    print("OCR MODELS READY")


def offline_check() -> None:
    """Check inference with Python network access blocked."""

    verify_models()

    def blocked(*args, **kwargs):

        raise RuntimeError(
            "Network access attempted during offline OCR check"
        )

    with ExitStack() as stack:

        for target in (
            "socket.create_connection",
            "socket.socket.connect",
            "socket.socket.connect_ex",
            "socket.getaddrinfo",
        ):

            stack.enter_context(
                patch(target, side_effect=blocked)
            )

        smoke_test()

    print("OFFLINE OCR CHECK: PASS")


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--offline-check",
        action="store_true",
    )

    args = parser.parse_args()

    if args.offline_check:
        offline_check()

    else:
        prepare()