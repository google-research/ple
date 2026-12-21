import io

import ezdxf

from ple_core.readers import parse_bytes


def make_dxf():
    """Create an in-memory DXF drawing."""

    drawing = ezdxf.new("R2010")
    drawing.units = 6

    return drawing, drawing.modelspace()


def parse_drawing(drawing, name="test.dxf"):
    """Serialize and parse a synthetic DXF drawing."""

    stream = io.StringIO()
    drawing.write(stream)

    return parse_bytes(
        name,
        stream.getvalue().encode("utf-8")
    )


def get_table(doc, column):
    """Find a structured table by its column name."""

    for table in doc.tables:

        if table and column in table[0]:
            return table

    raise AssertionError(
        f"Table containing {column!r} not found"
    )


def test_dxf_text_extraction():

    drawing, msp = make_dxf()

    msp.add_text(
        "PMP-101",
        dxfattribs={
            "layer": "P-EQUIP-TAG",
            "insert": (10, 20, 0)
        }
    )

    doc = parse_drawing(drawing)

    assert doc.kind == "dxf"
    assert "PMP-101" in doc.text
    assert "AC1024" in doc.text
    assert "Meters (code 6)" in doc.text

    table = get_table(doc, "Category")

    assert table[1][2] == "P-EQUIP-TAG"
    assert table[1][3] == "Equipment tag"
    assert table[1][4] == "(10, 20, 0)"
    assert table[1][5] == "PMP-101"

def test_dxf_mtext_extraction():

    drawing, msp = make_dxf()

    msp.add_mtext(
        r"Pressure: 127.5 psig\PHold: 120 minutes",
        dxfattribs={
            "layer": "G-NOTE"
        }
    )

    doc = parse_drawing(drawing)

    assert doc.kind == "dxf"

    table = get_table(doc, "Category")

    assert table[1][5] == (
        "Pressure: 127.5 psig\n"
        "Hold: 120 minutes"
    )

def test_dxf_polyline_coordinates():

    drawing, msp = make_dxf()

    entity = msp.add_lwpolyline(
        [
            (20, 46),
            (140, 46),
            (140, 0)
        ],
        dxfattribs={
            "layer": "P-PIPE"
        }
    )

    doc = parse_drawing(drawing)

    assert doc.kind == "dxf"

    table = get_table(doc, "Geometry")
    row = table[1]

    assert row[1] == entity.dxf.handle
    assert row[2] == "P-PIPE"
    assert row[3] == "LWPOLYLINE"

    assert (
        "Vertices=(20, 46, 0); "
        "(140, 46, 0); (140, 0, 0)"
        in row[4]
    )

    assert "Closed=False" in row[4]
    assert "Bulges=0, 0, 0" in row[4]

def test_dxf_closed_polyline():

    drawing, msp = make_dxf()

    msp.add_lwpolyline(
        [
            (0, 0),
            (20, 0),
            (20, 10),
            (0, 10)
        ],
        close=True,
        dxfattribs={
            "layer": "P-EQUIP"
        }
    )

    doc = parse_drawing(drawing)

    table = get_table(doc, "Geometry")

    assert doc.kind == "dxf"
    assert table[1][2] == "P-EQUIP"
    assert "Closed=True" in table[1][4]

def test_dxf_polyline_bulge():

    drawing, msp = make_dxf()

    msp.add_lwpolyline(
        [
            (0, 0, 0.5),
            (10, 0, 0)
        ],
        format="xyb"
    )

    doc = parse_drawing(drawing)

    table = get_table(doc, "Geometry")

    assert doc.kind == "dxf"
    assert "Bulges=0.5, 0" in table[1][4]

def test_dxf_circle_geometry():

    drawing, msp = make_dxf()

    msp.add_circle(
        center=(20, -28, 0),
        radius=2.2,
        dxfattribs={
            "layer": "P-TIEIN"
        }
    )

    doc = parse_drawing(drawing)

    table = get_table(doc, "Geometry")

    assert doc.kind == "dxf"
    assert table[1][3] == "CIRCLE"

    assert (
        "Center=(20, -28, 0)"
        in table[1][4]
    )

    assert "Radius=2.2" in table[1][4]

def test_dxf_tiein_candidate():

    drawing, msp = make_dxf()

    circle = msp.add_circle(
        center=(20, -28, 0),
        radius=2.2,
        dxfattribs={
            "layer": "P-TIEIN"
        }
    )

    msp.add_circle(
        center=(100, -28, 0),
        radius=2.2,
        dxfattribs={
            "layer": "P-TIEIN"
        }
    )

    label = msp.add_text(
        "TI-C1-01",
        dxfattribs={
            "layer": "P-TIEIN",
            "insert": (23, -29, 0)
        }
    )

    doc = parse_drawing(drawing)

    table = get_table(doc, "Symbol handle")
    row = table[1]

    assert doc.kind == "dxf"
    assert row[1] == "TI-C1-01"
    assert row[2] == label.dxf.handle
    assert row[3] == circle.dxf.handle
    assert row[4] == "(20, -28, 0)"

    assert abs(
        float(row[5]) - 10 ** 0.5
    ) < 1e-10

    assert row[6] == "Nearest symbol candidate"

    assert (
        "do not establish physical or hydraulic connectivity"
        in doc.note
    )

def test_dxf_superseded_revision():

    drawing, msp = make_dxf()

    msp.add_text(
        "REV A - SUPERSEDED BY REV C - DO NOT USE FOR CONSTRUCTION",
        dxfattribs={
            "layer": "G-TBLK"
        }
    )

    doc = parse_drawing(
        drawing,
        "old_revision.dxf"
    )

    assert doc.kind == "dxf"
    assert "WARNING:" in doc.text
    assert "SUPERSEDED BY REV C" in doc.text
    assert "Superseded" in doc.note

    assert "WARNING:" in doc.text[:500]

def test_dxf_current_revision():

    drawing, msp = make_dxf()

    msp.add_text(
        "REV C ISSUED FOR CONSTRUCTION",
        dxfattribs={
            "layer": "G-TBLK"
        }
    )

    doc = parse_drawing(
        drawing,
        "drawing_RevC.dxf"
    )

    assert doc.kind == "dxf"
    assert "REV C ISSUED FOR CONSTRUCTION" in doc.text
    assert "WARNING:" not in doc.text

def test_dxf_line_and_arc():

    drawing, msp = make_dxf()

    msp.add_line(
        (0, 0, 0),
        (10, 20, 0)
    )

    msp.add_arc(
        center=(5, 5, 0),
        radius=3,
        start_angle=0,
        end_angle=90
    )

    doc = parse_drawing(drawing)

    assert doc.kind == "dxf"

    table = get_table(doc, "Geometry")

    assert table[1][3] == "LINE"
    assert "Start=(0, 0, 0)" in table[1][4]
    assert "End=(10, 20, 0)" in table[1][4]

    assert table[2][3] == "ARC"
    assert "Radius=3" in table[2][4]
    assert "Start angle=0" in table[2][4]
    assert "End angle=90" in table[2][4]

def test_dxf_block_attributes():

    drawing, msp = make_dxf()

    block = drawing.blocks.new(
        name="PUMP_SYMBOL"
    )

    block.add_circle(
        center=(0, 0),
        radius=2
    )

    block.add_attdef(
        tag="EQUIPMENT_ID",
        insert=(0, 3)
    )

    reference = msp.add_blockref(
        "PUMP_SYMBOL",
        insert=(20, 30)
    )

    reference.add_auto_attribs({
        "EQUIPMENT_ID": "PMP-101"
    })

    doc = parse_drawing(drawing)

    assert doc.kind == "dxf"
    assert "PUMP_SYMBOL" in doc.text
    assert "EQUIPMENT_ID=PMP-101" in doc.text

    assert (
        "nested block geometry not expanded"
        in doc.note
    )

def test_dxf_paperspace_layout():

    drawing, msp = make_dxf()

    layout = drawing.layouts.new(
        "Sheet-A"
    )

    layout.add_text(
        "Engineering Drawing Sheet A"
    )

    doc = parse_drawing(drawing)

    assert doc.kind == "dxf"
    assert "Sheet-A" in doc.text

    table = get_table(doc, "Category")

    assert any(
        row[0] == "Sheet-A"
        and row[5] == "Engineering Drawing Sheet A"
        for row in table[1:]
    )

def test_dxf_empty_drawing():

    drawing, msp = make_dxf()

    doc = parse_drawing(drawing)

    assert doc.kind == "dxf"
    assert "Entities: 0" in doc.text
    assert doc.tables == []

def test_dxf_corrupted_file():

    doc = parse_bytes(
        "corrupted.dxf",
        b"This is not a valid DXF file"
    )

    assert doc.kind == "binary"
    assert "could not parse" in doc.note.lower()

def test_dxf_unsupported_entity():

    drawing, msp = make_dxf()

    msp.add_ellipse(
        center=(0, 0),
        major_axis=(10, 0),
        ratio=0.5
    )

    doc = parse_drawing(drawing)

    assert doc.kind == "dxf"
    assert "ELLIPSE: 1" in doc.text
    assert "Unsupported geometry types" in doc.note
    assert "ELLIPSE (1)" in doc.note

def test_dxf_binary_format():

    drawing, msp = make_dxf()

    msp.add_text("BINARY DXF TEST")

    stream = io.BytesIO()

    drawing.write(
        stream,
        fmt="bin"
    )

    doc = parse_bytes(
        "binary.dxf",
        stream.getvalue()
    )

    assert doc.kind == "dxf"
    assert "BINARY DXF TEST" in doc.text
