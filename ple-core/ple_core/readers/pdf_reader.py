"""Advanced PDF table extraction helpers."""

from __future__ import annotations

import io


MAX_TABLE_PAGES = 60
MAX_TABLE_CELLS = 100_000
MAX_PAGE_EDGES = 5_000


def _normalize_table(raw_table):

    return [
        [
            "" if cell is None else str(cell).strip()
            for cell in row
        ]
        for row in raw_table
    ]


def _looks_like_table(rows):

    if len(rows) < 2:
        return False

    columns = max(
        (len(row) for row in rows),
        default=0
    )

    if columns < 2:
        return False

    nonempty_rows = [
        row for row in rows
        if any(cell.strip() for cell in row)
    ]

    if len(nonempty_rows) < 2:
        return False

    nonempty_columns = {
        c
        for row in rows
        for c, cell in enumerate(row)
        if cell.strip()
    }

    return len(nonempty_columns) >= 2


def extract_pdf_tables(
    data: bytes,
    page_indices: list[int]
):

    """Extract native PDF tables by zero-based page index.

    Failure to extract tables must not prevent existing
    native text extraction or OCR.
    """

    result = {}
    notes = []

    # Avoid attempting secondary parsing of non-PDF data.
    if b"%PDF-" not in data[:1024]:
        return result, notes

    indices = list(
        dict.fromkeys(page_indices)
    )

    selected = indices[:MAX_TABLE_PAGES]

    if len(indices) > MAX_TABLE_PAGES:

        notes.append(
            "Table extraction page limit reached. "
            f"{len(indices) - MAX_TABLE_PAGES} page(s) "
            "were not checked for tables. "
            "Request smaller page ranges."
        )

    if not selected:
        return result, notes

    total_cells = 0
    errors = []
    skipped_complex = 0
    skipped_large = 0

    try:

        import pdfplumber

        with pdfplumber.open(
            io.BytesIO(data),
            pages=[i + 1 for i in selected]
        ) as pdf:

            for page in pdf.pages:

                page_index = page.page_number - 1

                try:

                    # Image-only scanned pages do not
                    # contain native text for table parsing.
                    if not page.chars:
                        continue

                    # Avoid expensive table detection on
                    # highly complex vector drawings.
                    if len(page.edges) > MAX_PAGE_EDGES:

                        skipped_complex += 1
                        continue

                    raw_tables = page.extract_tables(
                        table_settings={
                            "vertical_strategy": "lines",
                            "horizontal_strategy": "lines"
                        }
                    )

                    for raw_table in raw_tables:

                        table = _normalize_table(
                            raw_table
                        )

                        if not _looks_like_table(table):
                            continue

                        cells = sum(
                            len(row) for row in table
                        )

                        if (
                            total_cells + cells
                            > MAX_TABLE_CELLS
                        ):

                            skipped_large += 1
                            continue

                        result.setdefault(
                            page_index,
                            []
                        ).append(table)

                        total_cells += cells

                except Exception as exc:

                    errors.append(
                        f"Page {page_index + 1}: "
                        f"{type(exc).__name__}: {exc}"
                    )

                finally:

                    page.close()

    except Exception as exc:

        notes.append(
            "Table extraction unavailable: "
            f"{type(exc).__name__}: {exc}"
        )

    if errors:

        notes.append(
            f"Table extraction errors on "
            f"{len(errors)} page(s): "
            + "; ".join(errors[:5])
        )

    if skipped_complex:

        notes.append(
            f"{skipped_complex} complex drawing page(s) "
            "skipped due to table edge limit."
        )

    if skipped_large:

        notes.append(
            f"{skipped_large} table(s) skipped due to "
            "structured table cell limit."
        )

    return result, notes


# PDF page rendering limits

MAX_RENDER_PIXELS = 8_000_000
MAX_RENDER_SIDE = 3400


def render_pdf_page(
    data: bytes,
    page_index: int,
    dpi: int = 180,
) -> bytes:
    """Render one PDF page as a bounded PNG image.

    Page indices are zero-based.
    """

    import io
    import math

    import pypdfium2 as pdfium

    if not math.isfinite(dpi) or dpi <= 0:
        raise ValueError("DPI must be positive and finite")

    document = pdfium.PdfDocument(data)

    page = None
    bitmap = None
    image = None

    try:

        if not 0 <= page_index < len(document):
            raise IndexError(
                f"Invalid PDF page index: {page_index}"
            )

        page = document[page_index]

        width, height = page.get_size()

        if (
            not math.isfinite(width)
            or not math.isfinite(height)
            or width <= 0
            or height <= 0
        ):
            raise ValueError("Invalid PDF page dimensions")

        scale = min(
            dpi / 72,
            (MAX_RENDER_SIDE - 1) / max(width, height),
            math.sqrt(
                MAX_RENDER_PIXELS / (width * height)
            ),
        )

        # Account for rounding during rendering.
        while (
            math.ceil(width * scale)
            * math.ceil(height * scale)
            > MAX_RENDER_PIXELS
        ):
            scale *= 0.99

        bitmap = page.render(scale=scale)

        image = bitmap.to_pil()

        if (
            max(image.size) > MAX_RENDER_SIDE
            or image.width * image.height > MAX_RENDER_PIXELS
        ):
            raise ValueError(
                "Rendered page exceeds image limits"
            )

        buffer = io.BytesIO()

        image.save(buffer, format="PNG")

        return buffer.getvalue()

    finally:

        if image is not None:
            image.close()

        if bitmap is not None:
            bitmap.close()

        if page is not None:
            page.close()

        document.close()