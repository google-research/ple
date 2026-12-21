"""Document readers (owner: P3).

Contract:
    parse_bytes(name, data, pages=None) -> Doc      pure, easy to unit test
    await read_doc(bridge, path, pages=None) -> Doc reads the file from the task
                                                    container, then parses it

Files are read over the bridge and parsed here, in the harness container,
where our Python libraries are installed (the task container may not have
them).

Starter support: PDF text (pypdf), XLSX (openpyxl, values and formulas), DOCX
(python-docx, paragraphs and tables), CSV and plain text.
Ideas for P3: PDF tables (pdfplumber), rendering drawing pages to PNG
(pypdfium2) for a vision model, OCR for scanned pages, DXF summaries.
"""

from __future__ import annotations

import csv
import io
import pathlib
from typing import Any

from ple_core.types import Doc

TEXT_EXT = {".txt", ".md", ".json", ".yaml", ".yml", ".py", ".html", ".xml",
            ".ifc", ".log", ".ini", ".cfg", ".toml", ".tex", ".sql"}

TEXT_EXT.update({
    ".cc",
    ".hh",
    ".cpp",
    ".c",
    ".h",
    ".hpp",
    ".rst"
})
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}
MAX_ROWS = 400  # rows shown per sheet / table

_OCR_ENGINE = None


def _get_ocr_engine():
  """Initialize RapidOCR once, only when OCR is needed."""
  global _OCR_ENGINE

  if _OCR_ENGINE is None:
    from rapidocr import RapidOCR
    _OCR_ENGINE = RapidOCR()

  return _OCR_ENGINE


def _ocr_image(image_data: bytes) -> str:
    """Extract text from image bytes using bounded OCR."""

    import math
    import numpy as np
    from PIL import Image

    with Image.open(io.BytesIO(image_data)) as source:

        width, height = source.size

        pixels = width * height

        if pixels > MAX_OCR_INPUT_PIXELS:
            raise ValueError(
                f"OCR input exceeds pixel limit: {pixels}"
            )

        scale = min(
            1.0,
            MAX_OCR_SIDE / max(width, height),
            math.sqrt(
                MAX_OCR_PROCESSED_PIXELS / pixels
            ),
        )

        if scale < 1.0:

            source.thumbnail(
                (
                    max(1, int(width * scale)),
                    max(1, int(height * scale)),
                ),
                Image.Resampling.LANCZOS,
            )

        with source.convert("RGB") as image:

            image_array = np.asarray(image)

            result = _get_ocr_engine()(image_array)

    if not result or not result.txts:
        return ""

    return "\n".join(
        text.strip()
        for text in result.txts
        if text and text.strip()
    )


def parse_pages(spec: str | None, n: int) -> list[int]:
  """'3-5,8' -> [2, 3, 4, 7] (0-based), clipped to n pages. None -> all."""
  if not spec:
    return list(range(n))
  out: list[int] = []
  for part in str(spec).split(","):
    part = part.strip()
    if not part:
      continue
    a, _, b = part.partition("-")
    lo, hi = int(a), int(b or a)
    out.extend(i - 1 for i in range(lo, hi + 1) if 1 <= i <= n)
  return out


def _table_text(rows: list[list[str]], limit: int = MAX_ROWS) -> str:
  shown = rows[:limit]
  text = "\n".join(" | ".join(r) for r in shown)
  if len(rows) > limit:
    text += f"\n[... {len(rows) - limit} more rows]"
  return text


def _cell(v: Any) -> str:
  return "" if v is None else str(v)



MIN_IMAGE_WIDTH = 300
MIN_IMAGE_HEIGHT = 150
MAX_OCR_IMAGES_PER_PAGE = 5

MAX_IMAGE_INSPECTIONS_PER_PAGE = 64
MAX_PDF_OCR_CALLS = 12

MAX_OCR_INPUT_PIXELS = 64_000_000
MAX_OCR_PROCESSED_PIXELS = 8_000_000
MAX_OCR_SIDE = 3400


def _pdf(
    name: str,
    data: bytes,
    pages: str | None,
) -> Doc:

    import pypdf
    from PIL import Image

    from ple_core.readers.pdf_reader import (
        extract_pdf_tables,
        render_pdf_page,
    )

    reader = pypdf.PdfReader(io.BytesIO(data))

    n = len(reader.pages)

    selected_pages = parse_pages(pages, n)

    page_tables, table_notes = extract_pdf_tables(
        data,
        selected_pages,
    )

    tables = []
    chunks = []

    empty = 0
    ocr_pages = 0
    rendered_pages = 0
    ocr_calls = 0

    ocr_errors = []
    limited_pages = set()

    for i in selected_pages:

        page = reader.pages[i]

        # ----------------------------------------
        # 1. Native text extraction
        # ----------------------------------------

        try:

            text = page.extract_text() or ""

        except Exception as exc:

            text = ""

            ocr_errors.append(
                f"Page {i + 1}: "
                f"text extraction failed: {exc}"
            )

        image_texts = []
        recovered_text = []

        page_ocr_calls = 0

        # ----------------------------------------
        # 2. Embedded image OCR
        # ----------------------------------------

        try:

            images = page.images

            # Access images individually so that one
            # broken image does not stop all others.
            keys = (
                images.keys()
                if callable(getattr(images, "keys", None))
                else range(len(images))
            )

            for inspected, key in enumerate(keys):

                if inspected >= MAX_IMAGE_INSPECTIONS_PER_PAGE:
                    limited_pages.add(i)
                    break

                if page_ocr_calls >= MAX_OCR_IMAGES_PER_PAGE:
                    limited_pages.add(i)
                    break

                if ocr_calls >= MAX_PDF_OCR_CALLS:
                    limited_pages.add(i)
                    break

                try:

                    image = images[key]

                    image_data = image.data

                    with Image.open(
                        io.BytesIO(image_data)
                    ) as im:

                        width, height = im.size

                    # Ignore decorative fragments.
                    if (
                        width < MIN_IMAGE_WIDTH
                        or height < MIN_IMAGE_HEIGHT
                    ):
                        continue

                    if (
                        width * height
                        > MAX_OCR_INPUT_PIXELS
                    ):
                        limited_pages.add(i)
                        continue

                    # Count attempts, not successful results.
                    page_ocr_calls += 1
                    ocr_calls += 1

                    extracted = _ocr_image(image_data)

                    if extracted.strip():

                        recovered_text.append(extracted)

                        image_texts.append(
                            f"[OCR: {image.name}]\n"
                            f"{extracted}"
                        )

                except Exception as exc:

                    ocr_errors.append(
                        f"Page {i + 1}, image {key}: "
                        f"{type(exc).__name__}: {exc}"
                    )

        except Exception as exc:

            ocr_errors.append(
                f"Page {i + 1}: "
                f"image extraction failed: {exc}"
            )

        # ----------------------------------------
        # 3. Full-page rendering fallback
        # ----------------------------------------

        if (
            len(text.strip()) < 20
            and not recovered_text
            and b"%PDF-" in data[:1024]
        ):

            if ocr_calls >= MAX_PDF_OCR_CALLS:

                limited_pages.add(i)

            else:

                try:

                    rendered = render_pdf_page(
                        data,
                        i,
                    )

                    rendered_pages += 1
                    ocr_calls += 1

                    extracted = _ocr_image(rendered)

                    if extracted.strip():

                        recovered_text.append(extracted)

                        image_texts.append(
                            "[OCR: rendered page]\n"
                            + extracted
                        )

                except Exception as exc:

                    ocr_errors.append(
                        f"Page {i + 1}: "
                        f"rendering/OCR failed: "
                        f"{type(exc).__name__}: {exc}"
                    )

        # ----------------------------------------
        # 4. Combine extracted content
        # ----------------------------------------

        content = "\n".join(
            [text, *recovered_text]
        )

        if len(content.strip()) < 20:
            empty += 1

        if image_texts:

            text = (
                text.rstrip()
                + "\n\n"
                + "\n\n".join(image_texts)
            )

            ocr_pages += 1

        chunks.append(
            f"--- page {i + 1} ---\n{text}"
        )

        # ----------------------------------------
        # 5. Preserve existing structured tables
        # ----------------------------------------

        for table in page_tables.get(i, []):

            tables.append(table)

            chunks.append(
                f"\n=== table {len(tables)} "
                f"on page {i + 1} ===\n"
                + _table_text(table)
            )

    # --------------------------------------------
    # 6. Extraction status and limitations
    # --------------------------------------------

    notes = []

    if ocr_pages:

        notes.append(
            f"OCR was used on {ocr_pages} page(s)."
        )

    if rendered_pages:

        notes.append(
            f"Full-page rendering was used on "
            f"{rendered_pages} page(s)."
        )

    if empty:

        notes.append(
            f"{empty} page(s) have little "
            "or no extractable text."
        )

    if limited_pages:

        notes.append(
            f"OCR resource limits reached on "
            f"{len(limited_pages)} page(s). "
            "Request smaller page ranges or review "
            "the original drawings for additional detail."
        )

    if ocr_errors:

        notes.append(
            f"{len(ocr_errors)} OCR/image extraction "
            "error(s): "
            + "; ".join(ocr_errors[:8])
        )

    notes.extend(table_notes)

    if tables:

        notes.append(
            f"Extracted {len(tables)} structured "
            "native PDF table(s)."
        )

    return Doc(
        name,
        "pdf",
        "\n".join(chunks),
        tables=tables,
        pages=n,
        note=" ".join(notes),
    )



def _xlsx(name: str, data: bytes) -> Doc:
    import openpyxl
    from openpyxl.utils import get_column_letter

    values = openpyxl.load_workbook(
        io.BytesIO(data),
        data_only=True,
        read_only=True
    )

    formulas = None

    parts = []
    tables = []
    notes = []
    missing_cache = 0

    try:
        formulas = openpyxl.load_workbook(
            io.BytesIO(data),
            data_only=False,
            read_only=False
        )

        for fws in formulas.worksheets:

            ws = values[fws.title]

            rows = []
            sheet_parts = []
            comments = []

            max_row = fws.max_row
            max_col = fws.max_column

            # Preserve spreadsheet metadata
            sheet_parts.append(
                f"=== sheet: {fws.title} "
                f"({max_row} rows, {max_col} columns) ==="
            )

            sheet_parts.append(
                f"Visibility: {fws.sheet_state}"
            )

            # Preserve merged cell information
            merged = [
                str(r)
                for r in fws.merged_cells.ranges
            ]

            if merged:
                sheet_parts.append(
                    "Merged cells: " + ", ".join(merged)
                )

            # Read formulas and cached values together
            value_rows = ws.iter_rows(
                min_row=1,
                max_row=max_row,
                min_col=1,
                max_col=max_col,
                values_only=True
            )

            formula_rows = fws.iter_rows(
                min_row=1,
                max_row=max_row,
                min_col=1,
                max_col=max_col
            )

            for row_number, (vrow, frow) in enumerate(
                zip(value_rows, formula_rows), 1
            ):

                cells = []

                for value, cell in zip(vrow, frow):

                    if cell.data_type == "f":

                        formula = cell.value

                        # Handle special formula objects
                        if not isinstance(formula, str):
                            formula = getattr(
                                formula, "text", None
                            ) or "[special formula]"

                        if value is None:
                            missing_cache += 1

                            content = (
                                f"[no cached value] "
                                f"{{{formula}}}"
                            )
                        else:
                            content = (
                                f"{_cell(value)} "
                                f"{{{formula}}}"
                            )

                    else:
                        content = _cell(value)

                    cells.append(content)

                    # Extract cell comments
                    comment = getattr(cell, "comment", None)

                    if comment:
                        comments.append(
                            f"{cell.coordinate}: "
                            f"{comment.text}"
                        )

                # Preserve empty cells and row positions
                rows.append(cells)

            tables.append(rows)

            # Add Excel column letters and row numbers
            column_headers = ["Row"] + [
                get_column_letter(i)
                for i in range(1, max_col + 1)
            ]

            numbered_rows = [
                [str(i)] + row
                for i, row in enumerate(rows, 1)
            ]

            sheet_parts.append(
                _table_text(
                    [column_headers] + numbered_rows
                )
            )

            if comments:
                sheet_parts.append(
                    "Cell comments:\n"
                    + "\n".join(comments)
                )

            # Identify unsupported visual content
            image_count = len(fws._images)
            chart_count = len(fws._charts)

            if image_count:
                notes.append(
                    f"Sheet '{fws.title}' contains "
                    f"{image_count} embedded image(s); "
                    "image content not extracted."
                )

            if chart_count:
                notes.append(
                    f"Sheet '{fws.title}' contains "
                    f"{chart_count} chart(s); "
                    "chart content not extracted."
                )

            parts.append("\n".join(sheet_parts))

    finally:
        values.close()

        if formulas is not None:
            formulas.close()

    if missing_cache:
        notes.append(
            f"{missing_cache} formula cell(s) have "
            "no cached value. Formulas were preserved "
            "but not calculated."
        )

    notes.append(
        "Cells with formulas show as: value {=formula}"
    )

    return Doc(
        name,
        "xlsx",
        "\n\n".join(parts),
        tables=tables,
        note=" ".join(notes)
    )

def _docx(name: str, data: bytes) -> Doc:
    import docx
    from docx.text.paragraph import Paragraph
    from docx.table import Table

    d = docx.Document(io.BytesIO(data))

    parts = []
    tables = []
    seen_parts = set()

    def extract_blocks(container):
        for block in container.iter_inner_content():

            # Extract paragraphs and headings
            if isinstance(block, Paragraph):
                text = block.text.strip()

                if not text:
                    continue

                style = block.style.name if block.style else ""

                if style.startswith("Heading "):
                    level = style.split()[-1]

                    if level.isdigit():
                        level = min(6, max(1, int(level)))
                        text = f"{'#' * level} {text}"

                elif style == "Title":
                    text = f"# {text}"

                parts.append(text)

            # Extract tables in document order
            elif isinstance(block, Table):
                rows = [
                    [cell.text.strip() for cell in row.cells]
                    for row in block.rows
                ]

                tables.append(rows)

                parts.append(
                    f"\n=== table {len(tables)} ===\n"
                    f"{_table_text(rows)}"
                )

                # Extract nested tables
                seen_cells = set()

                for row in block.rows:
                    for cell in row.cells:
                        if cell._tc in seen_cells:
                            continue

                        seen_cells.add(cell._tc)

                        for nested in cell.tables:
                            extract_nested_table(nested)

    def extract_nested_table(table):
        rows = [
            [cell.text.strip() for cell in row.cells]
            for row in table.rows
        ]

        tables.append(rows)

        parts.append(
            f"\n=== nested table {len(tables)} ===\n"
            f"{_table_text(rows)}"
        )

        seen_cells = set()

        for row in table.rows:
            for cell in row.cells:
                if cell._tc in seen_cells:
                    continue

                seen_cells.add(cell._tc)

                for nested in cell.tables:
                    extract_nested_table(nested)

    def extract_section_part(container, label):
        if container.is_linked_to_previous:
            return

        part_name = str(container.part.partname)

        if part_name in seen_parts:
            return

        seen_parts.add(part_name)

        start = len(parts)

        extract_blocks(container)

        if len(parts) > start:
            parts.insert(start, f"\n=== {label} ===")

    # Extract headers
    for section in d.sections:
        extract_section_part(section.header, "header")
        extract_section_part(
            section.first_page_header, "first page header"
        )
        extract_section_part(
            section.even_page_header, "even page header"
        )

    # Extract main document in original order
    extract_blocks(d)

    # Extract footers
    for section in d.sections:
        extract_section_part(section.footer, "footer")
        extract_section_part(
            section.first_page_footer, "first page footer"
        )
        extract_section_part(
            section.even_page_footer, "even page footer"
        )

    return Doc(
        name,
        "docx",
        "\n".join(parts),
        tables=tables
    )

def _csv(name: str, data: bytes) -> Doc:
    import codecs
    from collections import Counter

    notes = []

    # 1. Detect and decode encoding
    if data.startswith(
        (codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)
    ):
        encoding = "utf-32"
        text = data.decode(encoding)

    elif data.startswith(
        (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
    ):
        encoding = "utf-16"
        text = data.decode(encoding)

    elif data.startswith(codecs.BOM_UTF8):
        encoding = "utf-8-sig"
        text = data.decode(encoding)

    else:
        try:
            encoding = "utf-8"
            text = data.decode(encoding)

        except UnicodeDecodeError:
            try:
                encoding = "cp1252"
                text = data.decode(encoding)

            except UnicodeDecodeError:
                encoding = "latin-1"
                text = data.decode(encoding)

    # Reject unexpected binary content
    if "\x00" in text:
        raise ValueError("Unexpected null bytes in CSV content")

    # 2. Handle empty files
    if not text.strip():
        return Doc(
            name,
            "csv",
            "",
            tables=[[]],
            note=f"Empty CSV file. Encoding: {encoding}."
        )

    # 3. Detect delimiter
    delimiter = ","

    try:
        dialect = csv.Sniffer().sniff(
            text[:8192],
            delimiters=",;\t|"
        )

        delimiter = dialect.delimiter

    except csv.Error:
        # Standard CSV fallback
        delimiter = ","

    # 4. Parse records
    rows = list(
        csv.reader(
            io.StringIO(text, newline=""),
            delimiter=delimiter,
            strict=True
        )
    )

    # 5. Identify inconsistent row widths
    widths = Counter(
        len(row)
        for row in rows
        if row
    )

    if len(widths) > 1:
        notes.append(
            "Inconsistent column counts detected: "
            + ", ".join(
                f"{width} columns in {count} row(s)"
                for width, count in sorted(widths.items())
            )
            + ". Original rows preserved."
        )

    # 6. Identify empty records
    empty_rows = sum(
        1 for row in rows
        if not any(cell.strip() for cell in row)
    )

    if empty_rows:
        notes.append(
            f"{empty_rows} empty row(s) preserved."
        )

    # 7. Preserve metadata
    notes.insert(
        0,
        f"Encoding: {encoding}. "
        f"Delimiter: {delimiter!r}. "
        f"Records: {len(rows)}."
    )

    # 8. Return existing Doc contract
    return Doc(
        name,
        "csv",
        _table_text(rows),
        tables=[rows],
        note=" ".join(notes)
    )


def parse_bytes(name: str, data: bytes, pages: str | None = None) -> Doc:
  """Parses a file's bytes by its extension. Never raises on bad content."""
  ext = pathlib.PurePosixPath(name).suffix.lower()
  try:
    if ext == ".pdf":
      return _pdf(name, data, pages)
    if ext in (".xlsx", ".xlsm"):
      return _xlsx(name, data)
    if ext == ".xls":
        from ple_core.readers.xls_reader import parse_xls

        return parse_xls(name, data)
    if ext == ".ies":
        from ple_core.readers.ies_reader import parse_ies

        return parse_ies(name, data)
    if ext == ".idf":
        from ple_core.readers.idf_reader import parse_idf

        return parse_idf(name, data)
    if ext == ".ply":
        from ple_core.readers.ply_reader import parse_ply

        return parse_ply(name, data)
    if ext == ".fcstd":
        from ple_core.readers.fcstd_reader import parse_fcstd

        return parse_fcstd(name, data)
    if ext == ".ifc":
        from ple_core.readers.ifc_reader import parse_ifc

        return parse_ifc(name, data)
    if ext == ".docx":
      return _docx(name, data)
    if ext == ".csv":
      return _csv(name, data)
    if ext == ".dxf":
      from ple_core.readers.dxf_reader import parse_dxf
      return parse_dxf(name, data)
    if ext in IMAGE_EXT:
      from ple_core.readers.image_reader import parse_image

      return parse_image(
          name,
          data,
          ocr=_ocr_image
      )
    if ext == ".sec":
        from ple_core.readers.sec_reader import parse_sec

        return parse_sec(name, data)

    if ext == ".eml":
            from ple_core.readers.eml_reader import parse_eml

            return parse_eml(name, data)
    if ext in TEXT_EXT or b"\x00" not in data[:4096]:

        from ple_core.readers.text_reader import parse_text

        return parse_text(name, data)

  except Exception as exc:
    return Doc(name, "binary", "", note=f"could not parse as {ext}: {type(exc).__name__}: {exc}")
  return Doc(name, "binary", "", note=f"binary file, {len(data)} bytes; no reader for {ext or 'this type'}")


async def read_doc(
    bridge: Any,
    path: str,
    pages: str | None = None,
) -> Doc:
    """Read a task file and parse its contents."""

    ext = pathlib.PurePosixPath(path).suffix.lower()

    if ext == ".ifc":

        from ple_core.readers.large_ifc import (
            read_ifc_bytes,
        )

        data = await read_ifc_bytes(
            bridge,
            path,
        )

    else:

        data = await bridge.read_file(path)

    return parse_bytes(path, data, pages)
