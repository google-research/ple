import io

from reportlab.platypus import (
    SimpleDocTemplate,
    Table,
    TableStyle,
    PageBreak,
    Spacer,
    Paragraph
)

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet

from ple_core import readers


def make_table(rows):

    table = Table(rows)

    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 1, colors.black)
    ]))

    return table


def make_pdf(blocks):

    buffer = io.BytesIO()

    SimpleDocTemplate(buffer).build(blocks)

    return buffer.getvalue()


def test_pdf_structured_table():

    data = make_pdf([
        make_table([
            ["Equipment", "Flow", "Power"],
            ["Pump A", "600", "30"],
            ["Pump B", "1200", "55"]
        ])
    ])

    doc = readers.parse_bytes("table.pdf", data)

    assert doc.kind == "pdf"

    assert doc.tables == [[
        ["Equipment", "Flow", "Power"],
        ["Pump A", "600", "30"],
        ["Pump B", "1200", "55"]
    ]]


def test_pdf_multiple_tables():

    data = make_pdf([
        make_table([
            ["Equipment", "Power"],
            ["Pump", "30"]
        ]),

        Spacer(1, 40),

        make_table([
            ["Pipe", "Diameter"],
            ["Line A", "100"]
        ])
    ])

    doc = readers.parse_bytes("multiple.pdf", data)

    assert len(doc.tables) == 2
    assert doc.tables[0][1][0] == "Pump"
    assert doc.tables[1][1][0] == "Line A"


def test_pdf_selected_page_tables():

    data = make_pdf([
        make_table([
            ["Equipment", "Power"],
            ["Pump A", "30"]
        ]),

        PageBreak(),

        make_table([
            ["Equipment", "Power"],
            ["Pump B", "55"]
        ])
    ])

    doc = readers.parse_bytes(
        "pages.pdf",
        data,
        pages="2"
    )

    assert doc.pages == 2
    assert len(doc.tables) == 1
    assert doc.tables[0][1][0] == "Pump B"

    assert "Pump A" not in doc.text
    assert "Pump B" in doc.text


def test_pdf_table_empty_cell():

    data = make_pdf([
        make_table([
            ["Component", "Reading"],
            ["Pump A", ""],
            ["Pump B", "25"]
        ])
    ])

    doc = readers.parse_bytes("empty.pdf", data)

    assert doc.tables[0][1][1] == ""


def test_pdf_plain_text_no_false_table():

    styles = getSampleStyleSheet()

    data = make_pdf([
        Paragraph(
            "The engineering inspection was completed successfully.",
            styles["Normal"]
        )
    ])

    doc = readers.parse_bytes("report.pdf", data)

    assert doc.kind == "pdf"
    assert doc.tables == []
    assert "inspection" in doc.text


def test_pdf_table_extraction_failure(monkeypatch):

    import pdfplumber

    data = make_pdf([
        make_table([
            ["Equipment", "Power"],
            ["Pump A", "30"]
        ])
    ])

    def fail(*args, **kwargs):

        raise RuntimeError(
            "Simulated table extraction failure"
        )

    monkeypatch.setattr(
        pdfplumber,
        "open",
        fail
    )

    doc = readers.parse_bytes("failure.pdf", data)

    assert doc.kind == "pdf"
    assert "Pump A" in doc.text
    assert "table extraction" in doc.note.lower()


def test_pdf_table_page_limit(monkeypatch):

    from ple_core.readers import pdf_reader

    monkeypatch.setattr(
        pdf_reader,
        "MAX_TABLE_PAGES",
        1
    )

    data = make_pdf([
        make_table([
            ["Equipment", "Power"],
            ["Pump A", "30"]
        ]),

        PageBreak(),

        make_table([
            ["Equipment", "Power"],
            ["Pump B", "55"]
        ])
    ])

    doc = readers.parse_bytes("limit.pdf", data)

    assert len(doc.tables) == 1
    assert "Pump B" in doc.text
    assert "limit" in doc.note.lower()


def test_pdf_table_cell_limit(monkeypatch):

    from ple_core.readers import pdf_reader

    monkeypatch.setattr(
        pdf_reader,
        "MAX_TABLE_CELLS",
        2
    )

    data = make_pdf([
        make_table([
            ["Equipment", "Power"],
            ["Pump A", "30"]
        ])
    ])

    doc = readers.parse_bytes("limit.pdf", data)

    assert doc.kind == "pdf"
    assert not doc.tables
    assert "Pump A" in doc.text
    assert "limit" in doc.note.lower()