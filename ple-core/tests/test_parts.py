import asyncio

import pytest

from ple_core import context, playbooks, readers, verify, writers
from ple_core.bridge import LocalBridge
from ple_core.tools import Toolbox
from ple_core.tools.units import convert_units

MD = """# Report
Some **text**.

| Item | Value |
|---|---|
| M | 56.25 |
| V | =B2*2 |

- one
- two
"""


@pytest.mark.parametrize("ext", ["docx", "pdf", "xlsx"])
def test_writers_roundtrip_through_readers(ext):
  data = writers.render(f"out.{ext}", MD)
  doc = readers.parse_bytes(f"out.{ext}", data)
  assert doc.kind == ext
  assert "56.25" in doc.text


def test_xlsx_formula_kept():
  doc = readers.parse_bytes("a.xlsx", writers.render("a.xlsx", MD))
  assert "=B2*2" in doc.text


def test_readers_csv_and_binary():
  assert readers.parse_bytes("a.csv", b"a,b\n1,2\n").tables == [[["a", "b"], ["1", "2"]]]
  assert readers.parse_bytes("a.bin", b"\x00\x01\x02").kind == "binary"
  assert readers.parse_bytes("bad.pdf", b"not a pdf").kind == "binary"
  assert readers.parse_pages("2-3,5", 4) == [1, 2]


def test_units():
  assert convert_units(1, "kip*ft", "kN*m") == pytest.approx(1.35582, rel=1e-4)
  with pytest.raises(ValueError):
    convert_units(1, "m", "kg")


def test_discipline():
  assert playbooks.detect_discipline("Size the feeder cable and breaker for the panel") == "electrical"
  assert playbooks.detect_discipline("Check the steel beam moment and deflection") == "structural"
  assert playbooks.detect_discipline("Estimate settlement of the foundation on clay soil") == "civil"
  assert playbooks.detect_discipline("Size the chiller and duct airflow") == "mechanical"


def test_checklist():
  c = verify.extract_checklist(
      "Read /app/files/in/spec.pdf. Write the memo to /app/files/out/output/memo.docx and a table to results.csv.")
  assert "/app/files/out/output/memo.docx" in c.deliverables
  assert "results.csv" in c.deliverables
  assert "docx" in c.formats


def test_context_shrink_and_render():
  ctx = context.Context("sys", "task")
  for i in range(30):
    ctx.add_tool_result(str(i), "x" * 50_000)
  assert len(ctx.render()) == len(ctx.messages)
  assert ctx.shrink()
  assert len(ctx.messages[2]["content"]) < 2000


def test_toolbox_and_verify(tmp_path):
  async def go():
    b = LocalBridge(tmp_path, "task", verbose=False)
    box = Toolbox(b)
    out, args = await box.call("write_document", '{"path": "output/r.docx", "markdown": "# Hi\\nok"}')
    assert "wrote" in out and box.written == ["output/r.docx"]
    out, args = await box.call("bash", "not json")
    assert out.startswith("error") and args == "{}"
    out, _ = await box.call("read_document", '{"path": "output/r.docx"}')
    assert "Hi" in out
    out, _ = await box.call("nope", "{}")
    assert "no tool" in out
    c = verify.extract_checklist("Write output/r.docx and output/missing.md")
    issues = await verify.verify(b, c, "Wrote r.docx")
    assert [i.where for i in issues if i.severity == "error"] == ["output/missing.md"]
  asyncio.run(go())



def test_pdf_reader_extracts_text():
  data = writers.render(
      "report.pdf",
      "# Cooling Water Report\n\nHydrostatic pressure test completed successfully."
  )

  doc = readers.parse_bytes("report.pdf", data)

  assert doc.kind == "pdf"
  assert "Cooling Water Report" in doc.text
  assert "Hydrostatic pressure test" in doc.text
  assert doc.pages == 1


def test_pdf_reader_multiple_pages():
  paragraphs = "\n\n".join(
      f"Section {i}: Engineering inspection result {i}."
      for i in range(150)
  )
  data = writers.render("multi.pdf", "# Engineering Report\n\n" + paragraphs)

  doc = readers.parse_bytes("multi.pdf", data)

  assert doc.kind == "pdf"
  assert doc.pages > 1
  assert "Section 0" in doc.text
  assert "Section 149" in doc.text



def test_pdf_reader_selected_pages():
  paragraphs = "\n\n".join(
      f"UniqueSection{i} " + ("engineering details " * 100)
      for i in range(3)
  )
  data = writers.render("pages.pdf", paragraphs)

  full_doc = readers.parse_bytes("pages.pdf", data)
  assert full_doc.pages >= 2

  selected = readers.parse_bytes("pages.pdf", data, pages="2")

  assert selected.kind == "pdf"
  assert selected.pages == full_doc.pages
  assert "--- page 2 ---" in selected.text
  assert "--- page 1 ---" not in selected.text



def test_pdf_reader_table_content():
  md = """# Inspection Report

| Component | Pressure |
|---|---|
| Pump A | 56.25 |
| Pump B | 62.50 |
"""
  data = writers.render("table.pdf", md)

  doc = readers.parse_bytes("table.pdf", data)

  assert doc.kind == "pdf"
  assert "Component" in doc.text
  assert "Pressure" in doc.text
  assert "56.25" in doc.text
  assert doc.tables == [
    [
        ["Component", "Pressure"],
        ["Pump A", "56.25"],
        ["Pump B", "62.50"]
    ]
]


def test_pdf_reader_corrupt_file():
  doc = readers.parse_bytes("broken.pdf", b"not a valid PDF")

  assert doc.kind == "binary"
  assert "could not parse" in doc.note


def test_pdf_reader_ocr_image(monkeypatch):
  from PIL import Image
  import io

  image_buffer = io.BytesIO()
  Image.new("RGB", (400, 200), "white").save(
      image_buffer, format="PNG"
  )
  image_data = image_buffer.getvalue()

  class FakeImage:
    name = "test.png"
    data = image_data

  class FakePage:
    images = [FakeImage()]

    def extract_text(self):
      return ""

  class FakeReader:
    pages = [FakePage()]

    def __init__(self, stream):
      pass

  class FakeResult:
    txts = ["Pressure applied: 127.5 psig"]

  class FakeOCR:
    def __call__(self, image):
      return FakeResult()

  import pypdf

  monkeypatch.setattr(pypdf, "PdfReader", FakeReader)
  monkeypatch.setattr(
      readers, "_get_ocr_engine", lambda: FakeOCR()
  )

  doc = readers._pdf("scan.pdf", b"fake", None)

  assert doc.kind == "pdf"
  assert "127.5 psig" in doc.text
  assert "OCR was used" in doc.note


def test_pdf_reader_ocr_failure_does_not_crash(monkeypatch):
  class FakePage:
    images = []

    def extract_text(self):
      return ""

  class FakeReader:
    pages = [FakePage()]

    def __init__(self, stream):
      pass

  import pypdf

  monkeypatch.setattr(pypdf, "PdfReader", FakeReader)

  doc = readers._pdf("scan.pdf", b"fake", None)

  assert doc.kind == "pdf"
  assert doc.pages == 1
  assert "little or no extractable text" in doc.note



def test_pdf_reader_skips_tiny_images(monkeypatch):
    from PIL import Image
    import io
    import pypdf

    image_buffer = io.BytesIO()
    Image.new("RGB", (20, 1), "white").save(
        image_buffer, format="PNG"
    )

    class FakeImage:
        name = "tiny.png"
        data = image_buffer.getvalue()

    class FakePage:
        images = [FakeImage()]

        def extract_text(self):
            return "This page already contains readable text."

    class FakeReader:
        pages = [FakePage()]

        def __init__(self, stream):
            pass

    class FakeOCR:
        def __call__(self, image):
            raise AssertionError("Tiny image should not be OCRed")

    monkeypatch.setattr(pypdf, "PdfReader", FakeReader)
    monkeypatch.setattr(
        readers, "_get_ocr_engine", lambda: FakeOCR()
    )

    doc = readers._pdf("tiny.pdf", b"fake", None)

    assert doc.kind == "pdf"
    assert "readable text" in doc.text



def test_docx_reader_headings():
    import io
    from docx import Document

    d = Document()

    d.add_heading("Engineering Specification", level=0)
    d.add_heading("Materials", level=1)
    d.add_heading("Carbon Steel", level=2)
    d.add_paragraph("ASTM A53 Grade B")

    buffer = io.BytesIO()
    d.save(buffer)

    doc = readers.parse_bytes(
        "headings.docx", buffer.getvalue()
    )

    assert doc.kind == "docx"
    assert "# Engineering Specification" in doc.text
    assert "# Materials" in doc.text
    assert "## Carbon Steel" in doc.text
    assert "ASTM A53 Grade B" in doc.text

def test_docx_reader_content_order():
    import io
    from docx import Document

    d = Document()

    d.add_paragraph("Pressure requirements")

    table = d.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Pressure"
    table.cell(0, 1).text = "127.5 psig"

    d.add_paragraph("Water quality requirements")

    table = d.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "pH"
    table.cell(0, 1).text = "7.6"

    buffer = io.BytesIO()
    d.save(buffer)

    doc = readers.parse_bytes(
        "ordered.docx", buffer.getvalue()
    )

    assert doc.kind == "docx"
    assert len(doc.tables) == 2

    assert (
        doc.text.index("Pressure requirements")
        < doc.text.index("127.5 psig")
        < doc.text.index("Water quality requirements")
        < doc.text.index("7.6")
    )

def test_docx_reader_headers_footers():
    import io
    from docx import Document

    d = Document()

    section = d.sections[0]

    section.header.paragraphs[0].text = (
        "Engineering Project - Revision 3"
    )

    section.footer.paragraphs[0].text = (
        "Confidential Technical Document"
    )

    d.add_paragraph("Hydronic piping requirements")

    buffer = io.BytesIO()
    d.save(buffer)

    doc = readers.parse_bytes(
        "sections.docx", buffer.getvalue()
    )

    assert doc.kind == "docx"
    assert "Engineering Project - Revision 3" in doc.text
    assert "Confidential Technical Document" in doc.text
    assert "Hydronic piping requirements" in doc.text

def test_docx_reader_nested_tables():
    import io
    from docx import Document

    d = Document()

    outer = d.add_table(rows=1, cols=1)
    cell = outer.cell(0, 0)

    cell.text = "Equipment specifications"

    nested = cell.add_table(rows=1, cols=2)

    nested.cell(0, 0).text = "Flow rate"
    nested.cell(0, 1).text = "600 gpm"

    buffer = io.BytesIO()
    d.save(buffer)

    doc = readers.parse_bytes(
        "nested.docx", buffer.getvalue()
    )

    assert doc.kind == "docx"
    assert len(doc.tables) == 2
    assert "Equipment specifications" in doc.text
    assert "Flow rate" in doc.text
    assert "600 gpm" in doc.text

def test_docx_reader_unicode():
    import io
    from docx import Document

    d = Document()

    text = "Temperature: 68°F; Diameter: Ø50 mm; Conductivity: 615 µS/cm; Area: 25 m²; pH ≤ 8.5"

    d.add_paragraph(text)

    buffer = io.BytesIO()
    d.save(buffer)

    doc = readers.parse_bytes(
        "unicode.docx", buffer.getvalue()
    )

    assert doc.kind == "docx"
    assert text in doc.text

def test_docx_reader_empty_document():
    import io
    from docx import Document

    d = Document()

    buffer = io.BytesIO()
    d.save(buffer)

    doc = readers.parse_bytes(
        "empty.docx", buffer.getvalue()
    )

    assert doc.kind == "docx"
    assert doc.text.strip() == ""
    assert not doc.tables

def test_docx_reader_corrupt_file():
    doc = readers.parse_bytes(
        "corrupt.docx",
        b"invalid docx content"
    )

    assert doc.kind == "binary"
    assert "could not parse" in doc.note.lower()


def test_xlsx_reader_multiple_sheets():
    import io
    from openpyxl import Workbook

    wb = Workbook()

    ws = wb.active
    ws.title = "Pipe Schedule"
    ws.append(["Line", "Diameter"])
    ws.append(["1041", 11.938])

    notes = wb.create_sheet("Notes")
    notes.append(["Use Revision C"])

    buffer = io.BytesIO()
    wb.save(buffer)

    doc = readers.parse_bytes(
        "multiple.xlsx", buffer.getvalue()
    )

    assert doc.kind == "xlsx"
    assert len(doc.tables) == 2
    assert "Pipe Schedule" in doc.text
    assert "Notes" in doc.text
    assert doc.tables[0][1] == ["1041", "11.938"]
    assert doc.tables[1][0] == ["Use Revision C"]

def test_xlsx_reader_empty_cells_and_rows():
    import io
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active

    ws["A1"] = "Pressure"
    ws["C1"] = "Temperature"
    ws["A3"] = 127.5
    ws["C3"] = 68

    buffer = io.BytesIO()
    wb.save(buffer)

    doc = readers.parse_bytes(
        "alignment.xlsx", buffer.getvalue()
    )

    assert doc.kind == "xlsx"

    table = doc.tables[0]

    assert len(table) == 3
    assert table[0] == ["Pressure", "", "Temperature"]
    assert table[1] == ["", "", ""]
    assert table[2] == ["127.5", "", "68"]

    assert "Row | A | B | C" in doc.text

def test_xlsx_reader_formula_without_cache():
    import io
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active

    ws["A1"] = 100
    ws["A2"] = 200
    ws["A3"] = "=SUM(A1:A2)"

    buffer = io.BytesIO()
    wb.save(buffer)

    doc = readers.parse_bytes(
        "formula.xlsx", buffer.getvalue()
    )

    assert doc.kind == "xlsx"

    assert "=SUM(A1:A2)" in doc.tables[0][2][0]
    assert "[no cached value]" in doc.tables[0][2][0]
    assert "no cached value" in doc.note.lower()
    assert "not calculated" in doc.note.lower()

def test_xlsx_reader_formula_with_cache():
    import io
    from zipfile import ZipFile
    from openpyxl import Workbook
    from xml.etree import ElementTree as ET

    wb = Workbook()
    ws = wb.active

    ws["A1"] = 100
    ws["A2"] = 200
    ws["A3"] = "=SUM(A1:A2)"

    original = io.BytesIO()
    wb.save(original)

    modified = io.BytesIO()

    ns = {
        "x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    }

    with ZipFile(original, "r") as source:
        with ZipFile(modified, "w") as target:

            for item in source.infolist():
                content = source.read(item.filename)

                if item.filename == "xl/worksheets/sheet1.xml":

                    root = ET.fromstring(content)

                    cell = root.find(
                        ".//x:c[@r='A3']", ns
                    )

                    value = cell.find("x:v", ns)

                    if value is None:
                        value = ET.SubElement(
                            cell, f"{{{ns['x']}}}v"
                        )

                    value.text = "300"

                    content = ET.tostring(root)

                target.writestr(item, content)

    doc = readers.parse_bytes(
        "cached.xlsx", modified.getvalue()
    )

    assert doc.kind == "xlsx"
    assert doc.tables[0][2][0] == "300 {=SUM(A1:A2)}"
    assert "no cached value" not in doc.note.lower()

def test_xlsx_reader_merged_cells():
    import io
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active

    ws.merge_cells("A1:C1")
    ws["A1"] = "Equipment Specifications"

    ws.append(["Tag", "Flow", "Pressure"])
    ws.append(["PMP-101", 1200, 300])

    buffer = io.BytesIO()
    wb.save(buffer)

    doc = readers.parse_bytes(
        "merged.xlsx", buffer.getvalue()
    )

    assert doc.kind == "xlsx"
    assert "Merged cells: A1:C1" in doc.text

    assert doc.tables[0][0] == [
        "Equipment Specifications", "", ""
    ]

    assert doc.tables[0][2] == [
        "PMP-101", "1200", "300"
    ]

def test_xlsx_reader_hidden_sheets():
    import io
    from openpyxl import Workbook

    wb = Workbook()

    wb.active.title = "Main"

    hidden = wb.create_sheet("Calculations")
    hidden.sheet_state = "hidden"
    hidden["A1"] = "Design pressure: 300 psig"

    very_hidden = wb.create_sheet("Constants")
    very_hidden.sheet_state = "veryHidden"
    very_hidden["A1"] = "Density: 62.4 lb/ft3"

    buffer = io.BytesIO()
    wb.save(buffer)

    doc = readers.parse_bytes(
        "hidden.xlsx", buffer.getvalue()
    )

    assert doc.kind == "xlsx"
    assert len(doc.tables) == 3

    assert "Visibility: hidden" in doc.text
    assert "Visibility: veryHidden" in doc.text

    assert "Design pressure: 300 psig" in doc.text
    assert "Density: 62.4 lb/ft3" in doc.text

def test_xlsx_reader_comments():
    import io
    from openpyxl import Workbook
    from openpyxl.comments import Comment

    wb = Workbook()
    ws = wb.active

    ws["B2"] = 127.5

    ws["B2"].comment = Comment(
        "Verified against hydrostatic test record",
        "Engineer"
    )

    buffer = io.BytesIO()
    wb.save(buffer)

    doc = readers.parse_bytes(
        "comments.xlsx", buffer.getvalue()
    )

    assert doc.kind == "xlsx"
    assert "Cell comments:" in doc.text

    assert (
        "B2: Verified against hydrostatic test record"
        in doc.text
    )

def test_xlsx_reader_engineering_values():
    import io
    from datetime import datetime
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active

    ws.append([
        "Date", "Temperature", "Conductivity",
        "Diameter", "Pressure", "Flow"
    ])

    ws.append([
        datetime(2026, 6, 22),
        "68°F",
        "615 µS/cm",
        "Ø50 mm",
        127.5,
        0
    ])

    buffer = io.BytesIO()
    wb.save(buffer)

    doc = readers.parse_bytes(
        "engineering.xlsx", buffer.getvalue()
    )

    assert doc.kind == "xlsx"

    assert "2026-06-22" in doc.text
    assert "68°F" in doc.text
    assert "615 µS/cm" in doc.text
    assert "Ø50 mm" in doc.text

    assert doc.tables[0][1][4] == "127.5"
    assert doc.tables[0][1][5] == "0"


def test_xlsx_reader_empty_workbook():
    import io
    from openpyxl import Workbook

    wb = Workbook()

    buffer = io.BytesIO()
    wb.save(buffer)

    doc = readers.parse_bytes(
        "empty.xlsx", buffer.getvalue()
    )

    assert doc.kind == "xlsx"
    assert len(doc.tables) == 1

    assert all(
        cell == ""
        for row in doc.tables[0]
        for cell in row
    )

def test_xlsx_reader_corrupt_file():

    doc = readers.parse_bytes(
        "corrupt.xlsx",
        b"invalid xlsx content"
    )

    assert doc.kind == "binary"
    assert "could not parse" in doc.note.lower()


def test_csv_reader_quoted_fields():
    data = (
        'Tag,Witness,Remarks\n'
        'TI-C1-01,"R. Aldana, CxA","Test ""PASS"""\n'
    ).encode("utf-8")

    doc = readers.parse_bytes("quoted.csv", data)

    assert doc.kind == "csv"
    assert doc.tables[0][1] == [
        "TI-C1-01",
        "R. Aldana, CxA",
        'Test "PASS"'
    ]

def test_csv_reader_multiline_fields():
    data = (
        'Tag,Remarks\n'
        'PMP-101,"Pressure verified\nNo leakage"\n'
    ).encode("utf-8")

    doc = readers.parse_bytes("multiline.csv", data)

    assert doc.kind == "csv"
    assert len(doc.tables[0]) == 2

    assert doc.tables[0][1][1] == (
        "Pressure verified\nNo leakage"
    )

def test_csv_reader_utf8_bom():
    data = (
        "Tag,Pressure\n"
        "PMP-101,127.5\n"
    ).encode("utf-8-sig")

    doc = readers.parse_bytes("bom.csv", data)

    assert doc.kind == "csv"
    assert doc.tables[0][0][0] == "Tag"
    assert doc.tables[0][1][1] == "127.5"
    assert "utf-8-sig" in doc.note

def test_csv_reader_utf16():
    data = (
        "Parameter,Value\n"
        "Temperature,68°F\n"
        "Diameter,Ø50 mm\n"
    ).encode("utf-16")

    doc = readers.parse_bytes("utf16.csv", data)

    assert doc.kind == "csv"
    assert doc.tables[0][1][1] == "68°F"
    assert doc.tables[0][2][1] == "Ø50 mm"
    assert "utf-16" in doc.note

def test_csv_reader_utf32():
    data = (
        "Parameter,Value\n"
        "Conductivity,615 µS/cm\n"
    ).encode("utf-32")

    doc = readers.parse_bytes("utf32.csv", data)

    assert doc.kind == "csv"
    assert doc.tables[0][1][1] == "615 µS/cm"
    assert "utf-32" in doc.note

def test_csv_reader_cp1252():
    data = (
        "Parameter,Value\n"
        "Temperature,68°F\n"
        "Diameter,Ø50 mm\n"
        "Conductivity,615 µS/cm\n"
    ).encode("cp1252")

    doc = readers.parse_bytes("legacy.csv", data)

    assert doc.kind == "csv"
    assert "68°F" in doc.text
    assert "Ø50 mm" in doc.text
    assert "615 µS/cm" in doc.text
    assert "cp1252" in doc.note

def test_csv_reader_alternative_delimiters():

    for delimiter in [";", "\t", "|"]:

        data = (
            f"Tag{delimiter}Pressure{delimiter}Flow\n"
            f"PMP-101{delimiter}127.5{delimiter}600\n"
            f"PMP-102{delimiter}150{delimiter}1200\n"
        ).encode("utf-8")

        doc = readers.parse_bytes(
            "delimiter.csv", data
        )

        assert doc.kind == "csv"

        assert doc.tables[0][0] == [
            "Tag", "Pressure", "Flow"
        ]

        assert doc.tables[0][1] == [
            "PMP-101", "127.5", "600"
        ]

        assert doc.tables[0][2] == [
            "PMP-102", "150", "1200"
        ]

        assert f"Delimiter: {delimiter!r}" in doc.note

def test_csv_reader_inconsistent_columns():

    data = (
        "Tag,Pressure,Flow\n"
        "PMP-101,127.5,600\n"
        "PMP-102,150\n"
        "PMP-103,200,1200,Extra\n"
    ).encode("utf-8")

    doc = readers.parse_bytes(
        "inconsistent.csv", data
    )

    assert doc.kind == "csv"

    assert len(doc.tables[0][0]) == 3
    assert len(doc.tables[0][1]) == 3
    assert len(doc.tables[0][2]) == 2
    assert len(doc.tables[0][3]) == 4

    assert (
        "inconsistent column counts"
        in doc.note.lower()
    )


def test_csv_reader_empty_cells_and_rows():

    data = (
        "Tag,Pressure,Flow\n"
        "PMP-101,,600\n"
        "\n"
        "PMP-102,150,\n"
    ).encode("utf-8")

    doc = readers.parse_bytes(
        "empty_cells.csv", data
    )

    assert doc.kind == "csv"
    assert len(doc.tables[0]) == 4

    assert doc.tables[0][1] == [
        "PMP-101", "", "600"
    ]

    assert doc.tables[0][2] == []

    assert doc.tables[0][3] == [
        "PMP-102", "150", ""
    ]

    assert "empty row(s) preserved" in doc.note

def test_csv_reader_empty_file():

    doc = readers.parse_bytes(
        "empty.csv", b""
    )

    assert doc.kind == "csv"
    assert doc.text == ""
    assert doc.tables == [[]]
    assert "empty csv" in doc.note.lower()

def test_csv_reader_malformed_quotes():

    data = (
        'Tag,Remarks\n'
        'PMP-101,"Unclosed quotation\n'
    ).encode("utf-8")

    doc = readers.parse_bytes(
        "malformed.csv", data
    )

    assert doc.kind == "binary"
    assert "could not parse" in doc.note.lower()

def test_csv_reader_binary_content():

    data = b"\x00\x01\x02\x03\x00\xff"

    doc = readers.parse_bytes(
        "binary.csv", data
    )

    assert doc.kind == "binary"
    assert "could not parse" in doc.note.lower()