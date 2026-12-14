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
            ".ifc", ".dxf", ".log", ".ini", ".cfg", ".toml", ".tex", ".sql"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}
MAX_ROWS = 400  # rows shown per sheet / table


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


def _pdf(name: str, data: bytes, pages: str | None) -> Doc:
  import pypdf

  reader = pypdf.PdfReader(io.BytesIO(data))
  n = len(reader.pages)
  chunks, empty = [], 0
  for i in parse_pages(pages, n):
    try:
      t = reader.pages[i].extract_text() or ""
    except Exception as exc:  # a broken page should not lose the others
      t = f"[page could not be read: {exc}]"
    if len(t.strip()) < 20:
      empty += 1
    chunks.append(f"--- page {i + 1} ---\n{t}")
  note = ""
  if empty:
    note = (f"{empty} page(s) have little or no text: probably drawings or "
            "scans; look at them another way (e.g. render to an image).")
  return Doc(name, "pdf", "\n".join(chunks), pages=n, note=note)


def _xlsx(name: str, data: bytes) -> Doc:
  import openpyxl

  values = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
  formulas = openpyxl.load_workbook(io.BytesIO(data), data_only=False, read_only=True)
  parts, tables = [], []
  for ws in values.worksheets:
    fws = formulas[ws.title]
    rows: list[list[str]] = []
    for vrow, frow in zip(ws.iter_rows(values_only=True), fws.iter_rows(values_only=True)):
      cells = []
      for v, f in zip(vrow, frow):
        if isinstance(f, str) and f.startswith("="):
          cells.append(f"{_cell(v)} {{{f}}}")  # value {formula}
        else:
          cells.append(_cell(v))
      while cells and cells[-1] == "":
        cells.pop()
      if cells:
        rows.append(cells)
    tables.append(rows)
    parts.append(f"=== sheet: {ws.title} ({len(rows)} rows) ===\n{_table_text(rows)}")
  return Doc(name, "xlsx", "\n\n".join(parts), tables=tables,
             note="cells with formulas show as: value {=formula}")


def _docx(name: str, data: bytes) -> Doc:
  import docx

  d = docx.Document(io.BytesIO(data))
  parts = [p.text for p in d.paragraphs if p.text.strip()]
  tables = []
  for k, t in enumerate(d.tables, 1):
    rows = [[c.text.strip() for c in r.cells] for r in t.rows]
    tables.append(rows)
    parts.append(f"\n=== table {k} ===\n{_table_text(rows)}")
  return Doc(name, "docx", "\n".join(parts), tables=tables)


def _csv(name: str, data: bytes) -> Doc:
  text = data.decode("utf-8", "replace")
  rows = list(csv.reader(io.StringIO(text)))
  return Doc(name, "csv", _table_text(rows), tables=[rows])


def parse_bytes(name: str, data: bytes, pages: str | None = None) -> Doc:
  """Parses a file's bytes by its extension. Never raises on bad content."""
  ext = pathlib.PurePosixPath(name).suffix.lower()
  try:
    if ext == ".pdf":
      return _pdf(name, data, pages)
    if ext in (".xlsx", ".xlsm"):
      return _xlsx(name, data)
    if ext == ".docx":
      return _docx(name, data)
    if ext == ".csv":
      return _csv(name, data)
    if ext in IMAGE_EXT:
      return Doc(name, "image", "", note=f"image, {len(data)} bytes; no text extracted")
    if ext in TEXT_EXT or b"\x00" not in data[:4096]:
      return Doc(name, "text", data.decode("utf-8", "replace"))
  except Exception as exc:
    return Doc(name, "binary", "", note=f"could not parse as {ext}: {type(exc).__name__}: {exc}")
  return Doc(name, "binary", "", note=f"binary file, {len(data)} bytes; no reader for {ext or 'this type'}")


async def read_doc(bridge: Any, path: str, pages: str | None = None) -> Doc:
  """Reads `path` from the task container and parses it."""
  data = await bridge.read_file(path)
  return parse_bytes(path, data, pages)
