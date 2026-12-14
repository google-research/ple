"""Deliverable writers (owner: P9).

Contract:
    render(path, markdown) -> bytes              build a file from Markdown, by extension
    await write(bridge, path, markdown) -> int   render it and write it into the task container
    final_message(summary, files) -> str         the text graders read with the files

The model writes Markdown (headings, paragraphs, bullet lists, | tables |) and
we turn it into .docx, .pdf or .xlsx here, so the task container needs no
Office libraries. Other extensions are written as the text itself.

For .xlsx, each "## Heading" starts a new sheet and each Markdown table (or
comma-separated lines) fills it; a cell starting with "=" becomes a formula.
Ideas for P9: equations, figures/plots in docx and pdf, cover pages, IFC edits.
"""

from __future__ import annotations

import csv
import io
import pathlib
import re
from typing import Any

Block = tuple[str, Any]  # ("h1".."h6" | "p" | "ul" | "ol" | "table", payload)


def parse_markdown(md: str) -> list[Block]:
  """Splits Markdown into simple blocks. Enough for reports, not a full parser."""
  blocks: list[Block] = []
  para: list[str] = []
  lines = md.splitlines()

  def flush():
    if para:
      blocks.append(("p", " ".join(s.strip() for s in para)))
      para.clear()

  i = 0
  while i < len(lines):
    line = lines[i].rstrip()
    s = line.strip()
    if not s:
      flush()
    elif m := re.match(r"^(#{1,6})\s+(.*)", s):
      flush()
      blocks.append((f"h{len(m.group(1))}", m.group(2).strip()))
    elif s.startswith("|"):
      flush()
      rows = []
      while i < len(lines) and lines[i].strip().startswith("|"):
        cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
        if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
          rows.append(cells)
        i += 1
      blocks.append(("table", rows))
      continue
    elif re.match(r"^[-*+]\s+", s):
      flush()
      items = []
      while i < len(lines) and re.match(r"^\s*[-*+]\s+", lines[i]):
        items.append(re.sub(r"^\s*[-*+]\s+", "", lines[i]).strip())
        i += 1
      blocks.append(("ul", items))
      continue
    elif re.match(r"^\d+[.)]\s+", s):
      flush()
      items = []
      while i < len(lines) and re.match(r"^\s*\d+[.)]\s+", lines[i]):
        items.append(re.sub(r"^\s*\d+[.)]\s+", "", lines[i]).strip())
        i += 1
      blocks.append(("ol", items))
      continue
    else:
      para.append(s)
    i += 1
  flush()
  return blocks


def _plain(text: str) -> str:
  """Drops **bold** / *italic* / `code` markers for formats without inline styles."""
  return re.sub(r"(\*\*|__|`)(.+?)\1", r"\2", text)


def to_docx(md: str) -> bytes:
  import docx

  d = docx.Document()
  for kind, val in parse_markdown(md):
    if kind.startswith("h"):
      d.add_heading(_plain(val), level=min(int(kind[1]), 4))
    elif kind == "p":
      d.add_paragraph(_plain(val))
    elif kind in ("ul", "ol"):
      style = "List Bullet" if kind == "ul" else "List Number"
      for item in val:
        d.add_paragraph(_plain(item), style=style)
    elif kind == "table" and val:
      ncols = max(len(r) for r in val)
      t = d.add_table(rows=len(val), cols=ncols)
      t.style = "Table Grid"
      for r, row in enumerate(val):
        for c in range(ncols):
          t.cell(r, c).text = _plain(row[c]) if c < len(row) else ""
      for cell in t.rows[0].cells:
        for p in cell.paragraphs:
          for run in p.runs:
            run.bold = True
  buf = io.BytesIO()
  d.save(buf)
  return buf.getvalue()


def to_pdf(md: str) -> bytes:
  from reportlab.lib import colors
  from reportlab.lib.pagesizes import A4
  from reportlab.lib.styles import getSampleStyleSheet
  from reportlab.platypus import ListFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
  from xml.sax.saxutils import escape

  styles = getSampleStyleSheet()

  def para(text, style="BodyText"):
    t = escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return Paragraph(t, styles[style])

  story = []
  for kind, val in parse_markdown(md):
    if kind.startswith("h"):
      story.append(para(val, {"h1": "Title", "h2": "Heading1", "h3": "Heading2"}.get(kind, "Heading3")))
    elif kind == "p":
      story.append(para(val))
    elif kind in ("ul", "ol"):
      story.append(ListFlowable([para(x) for x in val],
                                bulletType="bullet" if kind == "ul" else "1"))
    elif kind == "table" and val:
      ncols = max(len(r) for r in val)
      data = [[para(r[c]) if c < len(r) else "" for c in range(ncols)] for r in val]
      t = Table(data, repeatRows=1)
      t.setStyle(TableStyle([
          ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
          ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
          ("VALIGN", (0, 0), (-1, -1), "TOP"),
      ]))
      story.append(t)
    story.append(Spacer(1, 6))
  buf = io.BytesIO()
  SimpleDocTemplate(buf, pagesize=A4, title="Deliverable").build(story or [Spacer(1, 1)])
  return buf.getvalue()


def _number(v: str) -> Any:
  if v.startswith("="):
    return v
  try:
    return int(v) if re.fullmatch(r"-?\d+", v) else float(v)
  except ValueError:
    return v


def to_xlsx(md: str) -> bytes:
  import openpyxl

  wb = openpyxl.Workbook()
  wb.remove(wb.active)
  sheets: list[tuple[str, list[list[str]]]] = []
  name, rows = "Sheet1", []
  csv_lines: list[str] = []

  def close():
    nonlocal rows, csv_lines
    if csv_lines:
      rows += list(csv.reader(io.StringIO("\n".join(csv_lines))))
      csv_lines = []
    if rows:
      sheets.append((name, rows))
    rows = []

  for kind, val in parse_markdown(md):
    if kind.startswith("h"):
      close()
      name = re.sub(r"[\[\]:*?/\\]", "", _plain(val))[:31] or f"Sheet{len(sheets) + 1}"
    elif kind == "table":
      rows += val
    elif kind == "p":
      csv_lines.append(val)
  close()
  if not sheets:
    sheets = [("Sheet1", list(csv.reader(io.StringIO(md))))]
  used: set[str] = set()
  for nm, rws in sheets:
    base, k = nm, 2
    while nm in used:
      nm = f"{base[:28]}_{k}"
      k += 1
    used.add(nm)
    ws = wb.create_sheet(nm)
    for r in rws:
      ws.append([_number(_plain(c)) for c in r])
  buf = io.BytesIO()
  wb.save(buf)
  return buf.getvalue()


def render(path: str, markdown: str) -> bytes:
  ext = pathlib.PurePosixPath(path).suffix.lower()
  if ext == ".docx":
    return to_docx(markdown)
  if ext == ".pdf":
    return to_pdf(markdown)
  if ext in (".xlsx", ".xlsm"):
    return to_xlsx(markdown)
  return markdown.encode("utf-8")


async def write(bridge: Any, path: str, markdown: str) -> int:
  return await bridge.write_file(path, render(path, markdown))


def final_message(summary: str, files: list[str]) -> str:
  """Summary first, then the list of deliverables, for the rubric graders."""
  out = summary.strip()
  missing = [f for f in files if f not in out]
  if missing:
    out += "\n\nDeliverables:\n" + "\n".join(f"- {f}" for f in missing)
  return out
