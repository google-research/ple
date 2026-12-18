"""PDF (.pdf) deliverable generator (owner: P9)."""

from __future__ import annotations

import io
import os
import re
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from ple_core.writers.markdown import parse_markdown, plain_text, tokenize_inline

_PDF_FONT_CACHE: tuple[str, str] | None = None
_HEADING_KINDS = {"h1", "h2", "h3", "h4", "h5", "h6"}


def _ensure_pdf_fonts() -> tuple[str, str]:
  """Registers a Unicode TTF font if available on disk; falls back to Helvetica."""
  global _PDF_FONT_CACHE
  if _PDF_FONT_CACHE is not None:
    return _PDF_FONT_CACHE

  from reportlab.pdfbase import pdfmetrics
  from reportlab.pdfbase.ttfonts import TTFont

  candidates = [
      ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
       "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans"),
      ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
       "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "LiberationSans"),
      ("C:\\Windows\\Fonts\\arial.ttf", "C:\\Windows\\Fonts\\arialbd.ttf", "ArialUnicode"),
  ]
  for reg_path, bold_path, family in candidates:
    if os.path.exists(reg_path):
      try:
        pdfmetrics.registerFont(TTFont(family, reg_path))
        bold_name = f"{family}-Bold"
        if os.path.exists(bold_path):
          pdfmetrics.registerFont(TTFont(bold_name, bold_path))
        else:
          bold_name = family
        pdfmetrics.registerFontFamily(family, normal=family, bold=bold_name, italic=family, boldItalic=bold_name)
        _PDF_FONT_CACHE = (family, bold_name)
        return _PDF_FONT_CACHE
      except Exception:
        continue

  _PDF_FONT_CACHE = ("Helvetica", "Helvetica-Bold")
  return _PDF_FONT_CACHE


def _md_to_rl_xml(text: str) -> str:
  """Converts inline Markdown into XML-safe ReportLab Paragraph markup."""
  if not text:
    return ""
  parts: list[str] = []
  for seg, bold, italic, code in tokenize_inline(text):
    esc = xml_escape(seg)
    if code:
      esc = f'<font name="Courier">{esc}</font>'
    if bold:
      esc = f"<b>{esc}</b>"
    if italic:
      esc = f"<i>{esc}</i>"
    parts.append(esc)
  return "".join(parts)


def _compute_col_widths(rows: list[list[str]], total_width: float = 495.0) -> list[float]:
  """Computes proportional column widths bounded within A4 usable width so tables never clip."""
  ncols = max(len(r) for r in rows)
  if ncols <= 0:
    return []
  weights = [4.0] * ncols
  for r in rows[:30]:
    for c_idx in range(min(ncols, len(r))):
      cell_len = max((len(line) for line in plain_text(r[c_idx]).splitlines()), default=1)
      weights[c_idx] = max(weights[c_idx], min(float(cell_len), 42.0))
  min_w = max(36.0, min(65.0, total_width / (ncols * 1.5)))
  total_w = sum(weights) or 1.0
  raw = [max(min_w, total_width * (w / total_w)) for w in weights]
  scale = total_width / sum(raw)
  return [w * scale for w in raw]


def to_pdf(md: str, assets: dict[str, bytes] | None = None) -> bytes:
  from reportlab.lib import colors
  from reportlab.lib.pagesizes import A4
  from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
  from reportlab.pdfgen import canvas as rl_canvas
  from reportlab.platypus import (
      Image as RLImage,
      ListFlowable,
      Paragraph,
      Preformatted,
      SimpleDocTemplate,
      Spacer,
      Table,
      TableStyle,
  )

  font_reg, font_bold = _ensure_pdf_fonts()
  base = getSampleStyleSheet()
  assets = assets or {}

  styles = {
      "Title": ParagraphStyle("PLETitle", parent=base["Title"], fontName=font_bold, fontSize=17, leading=21, spaceAfter=8),
      "Heading1": ParagraphStyle("PLEH1", parent=base["Heading1"], fontName=font_bold, fontSize=13.5, leading=17, spaceBefore=8, spaceAfter=4),
      "Heading2": ParagraphStyle("PLEH2", parent=base["Heading2"], fontName=font_bold, fontSize=11.5, leading=15, spaceBefore=6, spaceAfter=3),
      "Heading3": ParagraphStyle("PLEH3", parent=base["Heading3"], fontName=font_bold, fontSize=10.5, leading=14, spaceBefore=4, spaceAfter=2),
      "BodyText": ParagraphStyle("PLEBody", parent=base["BodyText"], fontName=font_reg, fontSize=9.5, leading=13.5),
      "Caption": ParagraphStyle("PLECaption", parent=base["BodyText"], fontName=font_reg, fontSize=8.5, leading=11, alignment=1, textColor=colors.HexColor("#475569")),
      "TableCell": ParagraphStyle("PLECell", parent=base["BodyText"], fontName=font_reg, fontSize=8.5, leading=11.5),
      "TableHeader": ParagraphStyle("PLECellHdr", parent=base["BodyText"], fontName=font_bold, fontSize=8.5, leading=11.5, textColor=colors.white),
      "Quote": ParagraphStyle("PLEQuote", parent=base["BodyText"], fontName=font_reg, fontSize=9.5, leading=13, leftIndent=14, textColor=colors.HexColor("#334155")),
      "Code": ParagraphStyle("PLECode", parent=base["Code"], fontName="Courier", fontSize=8.5, leading=11, backColor=colors.HexColor("#F1F5F9")),
  }

  def make_para(text: str, style_key: str = "BodyText") -> Paragraph:
    markup = _md_to_rl_xml(text) or " "
    try:
      return Paragraph(markup, styles[style_key])
    except Exception:
      return Paragraph(xml_escape(plain_text(text)) or " ", styles[style_key])

  story: list[Any] = []
  blocks = parse_markdown(md)

  doc_title = "Engineering Deliverable"
  for kind, val in blocks:
    if kind == "h1" and val:
      doc_title = plain_text(val)[:75]
      break

  for kind, val in blocks:
    if kind in _HEADING_KINDS:
      sk = {"h1": "Title", "h2": "Heading1", "h3": "Heading2"}.get(kind, "Heading3")
      story.append(make_para(val, sk))
    elif kind == "p":
      img_m = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", val.strip())
      if img_m:
        caption = img_m.group(1).strip()
        raw_img = img_m.group(2).strip()
        img_path = raw_img.split()[0].strip("<>") if raw_img else ""
        img_bytes = assets.get(img_path)
        if img_bytes:
          try:
            rl_img = RLImage(io.BytesIO(img_bytes), width=420, height=240, kind="proportional")
            story.append(rl_img)
          except Exception:
            pass
        story.append(make_para(f"Figure: {caption or img_path}", "Caption"))
      else:
        story.append(make_para(val, "BodyText"))
    elif kind in ("ul", "ol"):
      items = [make_para(x, "BodyText") for x in val]
      if items:
        story.append(ListFlowable(items, bulletType="bullet" if kind == "ul" else "1"))
    elif kind == "quote":
      story.append(make_para(val, "Quote"))
    elif kind in ("code", "math"):
      story.append(Preformatted(val or " ", styles["Code"]))
    elif kind == "hr":
      hr_tbl = Table([[""]], colWidths=[495.0], rowHeights=[1.5])
      hr_tbl.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.HexColor("#CBD5E1"))]))
      story.append(hr_tbl)
    elif kind == "table" and val:
      ncols = max(len(r) for r in val)
      col_widths = _compute_col_widths(val, total_width=495.0)
      data = []
      for r_idx, r in enumerate(val):
        sk = "TableHeader" if r_idx == 0 else "TableCell"
        data.append([make_para(r[c] if c < len(r) else "", sk) for c in range(ncols)])
      t = Table(data, colWidths=col_widths, repeatRows=1, splitByRow=1)
      t.setStyle(TableStyle([
          ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
          ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F4E78")),
          ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
          ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("LEFTPADDING", (0, 0), (-1, -1), 5),
          ("RIGHTPADDING", (0, 0), (-1, -1), 5),
          ("TOPPADDING", (0, 0), (-1, -1), 4),
          ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
      ]))
      story.append(t)
    story.append(Spacer(1, 6))

  if not story:
    story.append(make_para("Engineering Deliverable Report — Generated Content", "BodyText"))

  class _NumberedCanvas(rl_canvas.Canvas):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
      super().__init__(*args, **kwargs)
      self._saved_page_states: list[dict[str, Any]] = []

    def showPage(self) -> None:
      self._saved_page_states.append(dict(self.__dict__))
      self._startPage()

    def save(self) -> None:
      total_pages = len(self._saved_page_states)
      for state in self._saved_page_states:
        self.__dict__.update(state)
        self._draw_chrome(total_pages)
        super().showPage()
      super().save()

    def _draw_chrome(self, total_pages: int) -> None:
      self.saveState()
      self.setFont(font_reg, 8)
      self.setFillColor(colors.HexColor("#64748B"))
      self.drawRightString(545, 812, doc_title)
      self.drawCentredString(297.5, 28, f"Page {self._pageNumber} of {total_pages}")
      self.restoreState()

  buf = io.BytesIO()
  doc = SimpleDocTemplate(
      buf,
      pagesize=A4,
      leftMargin=50,
      rightMargin=50,
      topMargin=50,
      bottomMargin=50,
      title=doc_title,
  )
  doc.build(story, canvasmaker=_NumberedCanvas)
  return buf.getvalue()