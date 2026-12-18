"""Comprehensive unit, contract, and edge-case tests for P9 deliverable writers."""

from __future__ import annotations

import asyncio
import base64
import io
import zipfile

import openpyxl
import pytest

from ple_core import readers, verify, writers
from ple_core.bridge import LocalBridge

FENCE = "`" * 3

RICH_ENGINEERING_MD = (
    "# Structural Calculation Memo — Beam B-12\n\n"
    "**Project:** North Bridge Rehabilitation  \n"
    "*Prepared by:* Structural Engineering Agent  \n"
    "Code reference: `ACI 318-19 §22.3`\n\n"
    "> **Design Note:** Factored moment demand $M_u$ must remain less than or equal to design capacity $\\phi M_n$.\n\n"
    "---\n\n"
    "## 1. Load & Capacity Summary\n\n"
    "| Load Case | Span (m) | Factored Moment M_u (kN·m) | Design Capacity φM_n (kN·m) | Utilization (M_u / φM_n) | Status (< 1.00) |\n"
    "| :--- | ---: | ---: | ---: | ---: | :---: |\n"
    "| Dead + Live (1.2D + 1.6L) | 8.50 | 1,245.50 | 1,500.00 | 0.83 | PASS |\n"
    "| Wind Uplift (0.9D + 1.0W) | 8.50 | 412.25 | 980.00 | 0.42 | PASS |\n"
    "| Total | | =SUM(C2:C3) | =AVERAGE(D2:D3) | =MAX(E2:E3) | OK |\n\n"
    "Notes: All moments include self-weight, dynamic impact, and partial safety factors.\n\n"
    "## 2. Verification Checks\n\n"
    "1. Flexural strength check: `M_u <= phi * M_n` verified at midspan.\n"
    "2. Deflection limit check: $\\Delta_{max} \\le L / 360$.\n\n"
    "- Reinforcement ratio within minimum and maximum limits.\n"
    "- Shear stirrup spacing checked near supports.\n\n"
    f"{FENCE}python\n"
    "def flexural_capacity(As, fy, d, a):\n"
    "    return 0.9 * As * fy * (d - a / 2.0)\n"
    f"{FENCE}\n"
)


@pytest.mark.parametrize("ext", ["docx", "pdf", "xlsx"])
def test_rich_markdown_roundtrip_and_unicode(ext):
  data = writers.render(f"output/report.{ext}", RICH_ENGINEERING_MD)
  assert len(data) > 200
  doc = readers.parse_bytes(f"output/report.{ext}", data)
  assert doc.kind == ext
  assert "1245.5" in doc.text or "1,245.50" in doc.text
  assert "PASS" in doc.text


def test_docx_code_block_does_not_pollute_extracted_tables():
  data = writers.render("output/memo.docx", RICH_ENGINEERING_MD)
  doc = readers.parse_bytes("output/memo.docx", data)
  assert len(doc.tables) == 1
  assert doc.tables[0][0][0] == "Load Case"


@pytest.mark.parametrize("ext", ["docx", "pdf", "xlsx"])
@pytest.mark.parametrize("empty_md", ["", "   \n\t\n  "])
def test_empty_input_never_produces_empty_or_unreadable_file(ext, empty_md):
  data = writers.render(f"empty.{ext}", empty_md)
  assert len(data) > 0
  doc = readers.parse_bytes(f"empty.{ext}", data)
  assert doc.kind == ext
  assert doc.text.strip() != ""
  if ext == "pdf":
    assert doc.note == ""


def test_pdf_xml_special_chars_and_wide_table_do_not_crash():
  tricky_md = """# Hydraulic & Thermal Check

Condition: `T_in < T_max && P_drop <= 50 kPa & Q > 0`.

| Parameter | Symbol | Formula | Min Limit | Max Limit | Measured | Unit | Remarks |
|---|---|---|---|---|---|---|---|
| Inlet Temp | T_1 | T_amb + ΔT | 10.0 | 85.0 | 62.4 | °C | Normal < 85°C & > 10°C |
| Pressure | P_1 | ρ * g * h | 100.0 | 500.0 | 310.5 | kPa | Within safe envelope |
"""
  pdf_bytes = writers.render("hydraulic.pdf", tricky_md)
  doc = readers.parse_bytes("hydraulic.pdf", pdf_bytes)
  assert doc.kind == "pdf"
  assert "310.5" in doc.text


def test_xlsx_ignores_prose_commas_and_coerces_numbers_and_formulas():
  data = writers.render("calc.xlsx", RICH_ENGINEERING_MD)
  wb = openpyxl.load_workbook(io.BytesIO(data), data_only=False)
  assert "1. Load & Capacity Summary" in wb.sheetnames
  ws = wb["1. Load & Capacity Summary"]

  assert ws["C2"].value == pytest.approx(1245.50)
  assert ws["D2"].value == pytest.approx(1500.00)
  assert ws["C4"].value == "=SUM(C2:C3)"
  all_values = [cell for row in ws.iter_rows(values_only=True) for cell in row if cell is not None]
  assert not any("dynamic impact" in str(v) for v in all_values)


def test_xlsx_duplicate_and_long_sheet_names_sanitized():
  md = """## Very Long Engineering Section Title Exceeding Thirty One Characters
| A | B |
|---|---|
| 1 | 2 |

## Very Long Engineering Section Title Exceeding Thirty One Characters
| A | B |
|---|---|
| 3 | 4 |
"""
  data = writers.render("sheets.xlsx", md)
  wb = openpyxl.load_workbook(io.BytesIO(data))
  assert len(wb.sheetnames) == 2
  assert all(len(name) <= 31 for name in wb.sheetnames)


def test_ragged_markdown_table_normalized():
  ragged = """| Col1 | Col2 | Col3 |
|---|---|
| only_one |
| a | b | c | d |
"""
  for ext in ("docx", "pdf", "xlsx", "csv"):
    data = writers.render(f"ragged.{ext}", ragged)
    assert len(data) > 0


def test_ifc_generation_produces_valid_step_header():
  ifc_md = (
      "# BIM Deliverable\n"
      f"{FENCE}json\n"
      '{\n'
      '  "project_name": "Steel Frame Warehouse",\n'
      '  "elements": [\n'
      '    {"ifc_class": "IfcBeam", "name": "B1", "properties": {"Span_m": 8.5, "Grade": "S355"}}\n'
      '  ]\n'
      '}\n'
      f"{FENCE}\n"
  )
  data = writers.render("model.ifc", ifc_md).decode("utf-8")
  assert "ISO-10303-21;" in data
  assert "IFC4" in data
  assert "Steel Frame Warehouse" in data


def test_end_to_end_verify_passes_all_deliverables(tmp_path):
  async def run():
    bridge = LocalBridge(tmp_path, "task", verbose=False)
    files = ["output/report.docx", "output/report.pdf", "output/calc.xlsx", "output/model.ifc"]
    for f in files:
      n = await writers.write(bridge, f, RICH_ENGINEERING_MD)
      assert n > 0
    msg = writers.final_message("Completed structural verification.", ["output/report.docx"])
    assert "output/report.docx" in msg

    checklist = verify.extract_checklist(
        "Write output/report.docx, output/report.pdf, output/calc.xlsx, and output/model.ifc."
    )
    issues = await verify.verify(bridge, checklist, writers.final_message("Done.", files))
    assert issues == []

  asyncio.run(run())


def test_bridge_embeds_images_and_updates_existing_ifc(tmp_path):
  tiny_png = base64.b64decode(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
  )

  async def run():
    bridge = LocalBridge(tmp_path, "task", verbose=False)
    await bridge.write_file("plots/beam_moment.png", tiny_png)

    md_with_fig = (
        "# Beam Analysis With Figure\n\n"
        "![Bending Moment Diagram](plots/beam_moment.png)\n\n"
        "All checks passed with margin.\n"
    )
    await writers.write(bridge, "output/fig_report.docx", md_with_fig)
    await writers.write(bridge, "output/fig_report.pdf", md_with_fig)

    docx_bytes = await bridge.read_file("output/fig_report.docx")
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
      assert any(name.startswith("word/media/") for name in zf.namelist())
      footer_xml = zf.read("word/footer1.xml").decode("utf-8")
      assert "NUMPAGES" in footer_xml

    pdf_doc = readers.parse_bytes("output/fig_report.pdf", await bridge.read_file("output/fig_report.pdf"))
    assert "Bending Moment Diagram" in pdf_doc.text

    initial_ifc = f"{FENCE}json\n" + '{"project_name": "Bridge Phase 1"}\n' + FENCE
    await writers.write(bridge, "output/bridge.ifc", initial_ifc)
    update_ifc = f"{FENCE}json\n" + '{"project_name": "Bridge Phase 2"}\n' + FENCE
    await writers.write(bridge, "output/bridge.ifc", update_ifc)
    updated_text = (await bridge.read_file("output/bridge.ifc")).decode("utf-8")
    assert "Bridge Phase 2" in updated_text

  asyncio.run(run())


def test_build_run_summary_and_final_message_table():
  summary_text = writers.build_run_summary(
      "Structural verification completed for Beam B-12.",
      ["output/report.docx", "output/calc.xlsx"],
      highlights=["Max utilization ratio = 0.83 (< 1.00)", "Deflection within L/360 limit"],
  )
  assert "Key Engineering Findings" in summary_text
  assert "`output/report.docx`" in summary_text
  assert "Excel Calculation Workbook (.xlsx)" in summary_text

  msg = writers.final_message("Analysis complete.", ["output/report.docx", "output/report.pdf"])
  assert "| `output/report.docx` |" in msg
  assert "| `output/report.pdf` |" in msg