"""Word (.docx) deliverable generator (owner: P9)."""

from __future__ import annotations

import io
import re
from typing import Any

from ple_core.writers.markdown import parse_markdown, plain_text, tokenize_inline

_HEADING_KINDS = {"h1", "h2", "h3", "h4", "h5", "h6"}


def _add_styled_runs(paragraph: Any, text: str) -> None:
  from docx.shared import Pt

  for seg, bold, italic, code in tokenize_inline(text):
    run = paragraph.add_run(seg)
    run.bold = bold
    run.italic = italic
    if code:
      run.font.name = "Consolas"
      run.font.size = Pt(9.5)


def _shade_paragraph(paragraph: Any, hex_color: str) -> None:
  from docx.oxml import parse_xml
  from docx.oxml.ns import nsdecls

  shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
  paragraph._p.get_or_add_pPr().append(shd)


def _shade_cell(cell: Any, hex_color: str) -> None:
  from docx.oxml import parse_xml
  from docx.oxml.ns import nsdecls

  shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
  cell._tc.get_or_add_tcPr().append(shd)


def _append_xml_field(paragraph: Any, field_name: str) -> None:
  """Appends a Word dynamic XML field (e.g., PAGE, NUMPAGES) to a paragraph."""
  from docx.oxml import OxmlElement
  from docx.oxml.ns import qn

  run = paragraph.add_run()
  fld_begin = OxmlElement("w:fldChar")
  fld_begin.set(qn("w:fldCharType"), "begin")
  instr = OxmlElement("w:instrText")
  instr.set(qn("xml:space"), "preserve")
  instr.text = f" {field_name} "
  fld_sep = OxmlElement("w:fldChar")
  fld_sep.set(qn("w:fldCharType"), "separate")
  fld_end = OxmlElement("w:fldChar")
  fld_end.set(qn("w:fldCharType"), "end")
  run._r.extend([fld_begin, instr, fld_sep, fld_end])


def _configure_header_footer(doc: Any, title_text: str) -> None:
  """Adds a subtle running header and 'Page X of Y' footer to the Word document."""
  from docx.enum.text import WD_ALIGN_PARAGRAPH
  from docx.shared import Pt, RGBColor

  section = doc.sections[0]
  hdr_p = section.header.paragraphs[0]
  hdr_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
  hrun = hdr_p.add_run(title_text[:80])
  hrun.font.size = Pt(8.5)
  hrun.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

  ftr_p = section.footer.paragraphs[0]
  ftr_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
  r1 = ftr_p.add_run("Page ")
  r1.font.size = Pt(8.5)
  r1.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
  _append_xml_field(ftr_p, "PAGE")
  r2 = ftr_p.add_run(" of ")
  r2.font.size = Pt(8.5)
  r2.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
  _append_xml_field(ftr_p, "NUMPAGES")


def to_docx(md: str, assets: dict[str, bytes] | None = None) -> bytes:
  import docx
  from docx.enum.text import WD_ALIGN_PARAGRAPH
  from docx.shared import Inches, Pt, RGBColor

  d = docx.Document()
  blocks = parse_markdown(md)
  assets = assets or {}

  doc_title = "Engineering Deliverable"
  for kind, val in blocks:
    if kind == "h1" and val:
      doc_title = plain_text(val)
      break
  _configure_header_footer(d, doc_title)

  if not blocks:
    p = d.add_paragraph("Engineering Deliverable Report — Generated Content")
    p.runs[0].italic = True
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()

  for kind, val in blocks:
    if kind in _HEADING_KINDS:
      level = min(int(kind[1]), 4)
      h = d.add_heading("", level=level)
      _add_styled_runs(h, val)
    elif kind == "p":
      img_m = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", val.strip())
      if img_m:
        caption = img_m.group(1).strip()
        raw_img = img_m.group(2).strip()
        img_path = raw_img.split()[0].strip("<>") if raw_img else ""
        img_bytes = assets.get(img_path)
        if img_bytes:
          try:
            pic_p = d.add_paragraph()
            pic_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pic_p.add_run().add_picture(io.BytesIO(img_bytes), width=Inches(5.6))
          except Exception:
            pass
        cap_p = d.add_paragraph(f"Figure: {caption or img_path}")
        cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if cap_p.runs:
          cap_p.runs[0].italic = True
          cap_p.runs[0].font.size = Pt(9)
      else:
        p = d.add_paragraph()
        _add_styled_runs(p, val)
    elif kind in ("ul", "ol"):
      style_name = "List Bullet" if kind == "ul" else "List Number"
      for idx, item in enumerate(val, start=1):
        try:
          p = d.add_paragraph(style=style_name)
        except KeyError:
          p = d.add_paragraph()
          p.add_run("• " if kind == "ul" else f"{idx}. ")
        _add_styled_runs(p, item)
    elif kind == "quote":
      p = d.add_paragraph()
      p.paragraph_format.left_indent = Inches(0.35)
      _add_styled_runs(p, val)
      for r in p.runs:
        r.italic = True
        r.font.color.rgb = RGBColor(0x33, 0x41, 0x55)
    elif kind in ("code", "math"):
      p = d.add_paragraph()
      p.paragraph_format.left_indent = Inches(0.2)
      p.paragraph_format.right_indent = Inches(0.2)
      _shade_paragraph(p, "F1F5F9")
      run = p.add_run(val or " ")
      run.font.name = "Consolas"
      run.font.size = Pt(9.5)
    elif kind == "hr":
      p = d.add_paragraph("─" * 50)
      if p.runs:
        p.runs[0].font.color.rgb = RGBColor(0x94, 0xA3, 0xB8)
    elif kind == "table" and val:
      ncols = max(len(r) for r in val)
      t = d.add_table(rows=len(val), cols=ncols)
      try:
        t.style = "Table Grid"
      except KeyError:
        pass
      for r_idx, row in enumerate(val):
        for c_idx in range(ncols):
          cell = t.cell(r_idx, c_idx)
          cell.text = ""
          p = cell.paragraphs[0]
          cell_text = row[c_idx] if c_idx < len(row) else ""
          _add_styled_runs(p, cell_text)
          if r_idx == 0:
            _shade_cell(cell, "1F4E78")
            for run in p.runs:
              run.bold = True
              run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
          elif r_idx % 2 == 1:
            _shade_cell(cell, "F8FAFC")
      d.add_paragraph()

  buf = io.BytesIO()
  d.save(buf)
  return buf.getvalue()