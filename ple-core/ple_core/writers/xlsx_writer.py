"""Excel (.xlsx / .xlsm) deliverable generator (owner: P9)."""

from __future__ import annotations

import csv
import io
import re
from typing import Any

from ple_core.writers.markdown import parse_markdown, plain_text

_HEADING_KINDS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_PASS_TOKENS = {"PASS", "PASSED", "OK", "SAFE", "COMPLIANT"}
_FAIL_TOKENS = {"FAIL", "FAILED", "UNSAFE", "ERROR", "NON-COMPLIANT"}


def coerce_cell(v: str) -> Any:
  """Coerces numeric strings (including comma-formatted numbers) while preserving Excel formulas."""
  s = v.strip()
  if not s:
    return ""
  if s.startswith("="):
    return s
  cleaned = s.replace(",", "")
  if re.fullmatch(r"-?\d+", cleaned):
    try:
      return int(cleaned)
    except ValueError:
      return s
  if re.fullmatch(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", cleaned):
    try:
      return float(cleaned)
    except ValueError:
      return s
  return s


def _looks_like_csv_row(line: str) -> bool:
  """Returns True only when a line resembles delimited tabular data rather than prose."""
  s = line.strip()
  if "," not in s or s.endswith("."):
    return False
  parts = [p.strip() for p in next(csv.reader([s]))]
  if len(parts) < 2:
    return False
  # Reject prose clauses containing multiple spaces per field (e.g. "Notes: All moments include...")
  if any(len(p.split()) > 3 and not p.startswith("=") for p in parts):
    return False
  return True


def to_xlsx(md: str) -> bytes:
  import openpyxl
  from openpyxl.styles import Font, PatternFill
  from openpyxl.utils import get_column_letter

  wb = openpyxl.Workbook()
  wb.remove(wb.active)
  sheets: list[tuple[str, list[list[str]]]] = []
  name = "Sheet1"
  rows: list[list[str]] = []
  csv_lines: list[str] = []

  def close() -> None:
    nonlocal rows, csv_lines
    if csv_lines:
      rows.extend(list(csv.reader(io.StringIO("\n".join(csv_lines)))))
      csv_lines = []
    if rows:
      sheets.append((name, rows))
    rows = []

  for kind, val in parse_markdown(md):
    if kind in _HEADING_KINDS:
      close()
      sanitized = re.sub(r"[\[\]:*?/\\]", "", plain_text(val)).strip().strip("'")
      name = sanitized[:31] or f"Sheet{len(sheets) + 1}"
    elif kind == "table":
      if csv_lines:
        rows.extend(list(csv.reader(io.StringIO("\n".join(csv_lines)))))
        csv_lines = []
      rows.extend(val)
    elif kind == "p":
      if _looks_like_csv_row(val):
        csv_lines.append(val)
    elif kind == "code":
      code_rows = [ln for ln in val.splitlines() if ln.strip() and "," in ln]
      if code_rows:
        rows.extend(list(csv.reader(io.StringIO("\n".join(code_rows)))))

  close()

  if not sheets:
    raw_lines = [ln for ln in md.splitlines() if ln.strip()]
    if raw_lines and any("," in ln for ln in raw_lines):
      sheets = [("Sheet1", list(csv.reader(io.StringIO("\n".join(raw_lines)))))]
    else:
      sheets = [("Sheet1", [["Deliverable"], [md.strip() or "Engineering Deliverable"]])]

  header_font = Font(bold=True, color="FFFFFF")
  header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
  pass_font = Font(bold=True, color="166534")
  pass_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
  fail_font = Font(bold=True, color="991B1B")
  fail_fill = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")

  used: set[str] = set()
  for nm, rws in sheets:
    base_nm = nm
    k = 2
    while nm.lower() in used:
      nm = f"{base_nm[:28]}_{k}"
      k += 1
    used.add(nm.lower())

    ws = wb.create_sheet(nm)
    col_widths: dict[int, int] = {}

    for r_idx, r in enumerate(rws, start=1):
      coerced = [coerce_cell(plain_text(str(c))) for c in r]
      ws.append(coerced)
      for c_idx, cell_val in enumerate(coerced, start=1):
        text_len = len(str(cell_val))
        col_widths[c_idx] = max(col_widths.get(c_idx, 10), min(text_len + 4, 45))
        cell = ws.cell(row=r_idx, column=c_idx)
        if r_idx == 1 and len(rws) > 1:
          cell.font = header_font
          cell.fill = header_fill
        elif isinstance(cell_val, str):
          upper = cell_val.strip().upper()
          if upper in _PASS_TOKENS:
            cell.font = pass_font
            cell.fill = pass_fill
          elif upper in _FAIL_TOKENS:
            cell.font = fail_font
            cell.fill = fail_fill

    if len(rws) > 1:
      ws.freeze_panes = "A2"

    for c_idx, width in col_widths.items():
      ws.column_dimensions[get_column_letter(c_idx)].width = width

  buf = io.BytesIO()
  wb.save(buf)
  return buf.getvalue()