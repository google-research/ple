from ple_core import readers


def parse(text):
    return readers.parse_bytes(
        "sample.idf",
        text.encode("utf-8")
    )


def test_idf_basic_object():

    doc = parse("Zone, Main Hall;")

    assert doc.kind == "idf"
    assert "Zone" in doc.text
    assert "Main Hall" in doc.text
    assert len(doc.tables) == 1


def test_idf_original_text_preserved():

    text = (
        "! Engineering comment\n"
        "Zone,\n"
        "  Main Hall; !- Name\n"
    )

    doc = parse(text)

    assert doc.text == text


def test_idf_field_comments():

    doc = parse(
        "Curve:Quadratic,\n"
        "  TestCurve, !- Name\n"
        "  1.25; !- Coefficient1 Constant\n"
    )

    table = doc.tables[0]

    assert table[2][3] == "TestCurve"
    assert table[2][4] == "Name"

    assert table[3][3] == "1.25"
    assert table[3][4] == "Coefficient1 Constant"


def test_idf_empty_fields():

    doc = parse("Zone, Hall,,25;")

    table = doc.tables[0]

    assert table[2][3] == "Hall"
    assert table[3][3] == ""
    assert table[4][3] == "25"


def test_idf_multiple_objects():

    doc = parse(
        "Zone, Hall A;\n"
        "Zone, Hall B;\n"
        "Material, Concrete;"
    )

    objects = [
        row for row in doc.tables[0][1:]
        if row[2] == "0"
    ]

    assert len(objects) == 3

    assert [row[1] for row in objects] == [
        "Zone", "Zone", "Material"
    ]


def test_idf_quoted_values():

    doc = parse(
        'Zone, "Hall, West; Level!1", 25;'
    )

    table = doc.tables[0]

    assert table[2][3] == '"Hall, West; Level!1"'
    assert table[3][3] == "25"


def test_idf_comment_delimiters():

    doc = parse(
        "! Ignore commas, and semicolons;\n"
        "Zone, Main Hall; ! another comment;\n"
    )

    objects = [
        row for row in doc.tables[0][1:]
        if row[2] == "0"
    ]

    assert len(objects) == 1


def test_idf_scientific_notation():

    doc = parse(
        "Curve:Quadratic, Test, 0.476428E+00, -0.2E-03;"
    )

    table = doc.tables[0]

    assert table[3][3] == "0.476428E+00"
    assert table[4][3] == "-0.2E-03"


def test_idf_incomplete_object():

    doc = parse(
        "Zone, Valid;\n"
        "Zone, Unfinished"
    )

    assert doc.kind == "idf"
    assert "incomplete" in doc.note.lower()

    objects = [
        row for row in doc.tables[0][1:]
        if row[2] == "0"
    ]

    assert len(objects) == 1
    assert "Unfinished" in doc.text


def test_idf_missing_object_type():

    doc = parse(", Invalid;")

    assert not doc.tables
    assert "empty object type" in doc.note.lower()


def test_idf_invalid_binary():

    doc = readers.parse_bytes(
        "invalid.idf",
        b"\x00\xff\x00\xff"
    )

    assert doc.kind == "binary"


def test_idf_uppercase_extension():

    doc = readers.parse_bytes(
        "MODEL.IDF",
        b"Zone, Test Zone;"
    )

    assert doc.kind == "idf"