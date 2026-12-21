import pytest

from ple_core import readers


def make_ies(
    tilt="NONE",
    tilt_data="",
    numeric_data=None
):

    if numeric_data is None:
        numeric_data = """
1 1000 2 3 2 1 2 -0.152 0 0
1 1 12
0 45 90
0 90
100 75 0
80 50 0
"""

    return (
        "IESNA:LM-63-2002\n"
        "[MANUFAC] Example Lighting\n"
        "[LUMCAT] TEST-001\n"
        "[MORE] Additional fixture information\n"
        f"TILT={tilt}\n"
        f"{tilt_data}\n"
        f"{numeric_data}"
    ).encode("utf-8")


def test_ies_basic_metadata():

    doc = readers.parse_bytes(
        "fixture.ies",
        make_ies()
    )

    assert doc.kind == "ies"
    assert "LM-63-2002" in doc.text
    assert "Example Lighting" in doc.text
    assert "TEST-001" in doc.text
    assert "Additional fixture information" in doc.text


def test_ies_numeric_header():

    doc = readers.parse_bytes(
        "fixture.ies",
        make_ies()
    )

    assert "Lumens per lamp: 1000" in doc.text
    assert "Input watts: 12" in doc.text
    assert "Candela multiplier: 2" in doc.text


def test_ies_angle_counts():

    doc = readers.parse_bytes(
        "fixture.ies",
        make_ies()
    )

    assert "Vertical angles: 3" in doc.text
    assert "Horizontal angles: 2" in doc.text


def test_ies_candela_matrix():

    doc = readers.parse_bytes(
        "fixture.ies",
        make_ies()
    )

    assert len(doc.tables) == 1

    table = doc.tables[0]

    assert table[0][1:] == ["0", "45", "90"]
    assert table[1] == ["0", "100", "75", "0"]
    assert table[2] == ["90", "80", "50", "0"]


def test_ies_negative_dimension():

    doc = readers.parse_bytes(
        "fixture.ies",
        make_ies()
    )

    assert "Width: -0.152" in doc.text


def test_ies_tilt_include():

    doc = readers.parse_bytes(
        "fixture.ies",
        make_ies(
            tilt="INCLUDE",
            tilt_data="1 2\n0 90\n1.0 0.5"
        )
    )

    assert doc.kind == "ies"
    assert "Tilt factors: 1.0, 0.5" in doc.text
    assert len(doc.tables[0]) == 3


def test_ies_external_tilt():

    doc = readers.parse_bytes(
        "fixture.ies",
        make_ies(tilt="example.tlt")
    )

    assert doc.kind == "ies"
    assert "example.tlt" in doc.text
    assert "not loaded" in doc.note.lower()


def test_ies_truncated_matrix():

    numeric_data = """
1 1000 1 3 2 1 2 1 1 0
1 1 12
0 45 90
0 90
100 75 0
"""

    doc = readers.parse_bytes(
        "truncated.ies",
        make_ies(numeric_data=numeric_data)
    )

    assert doc.kind == "ies"
    assert not doc.tables
    assert "incomplete" in doc.note.lower()


def test_ies_invalid_angle_count():

    numeric_data = """
1 1000 1 0 2 1 2 1 1 0
1 1 12
"""

    doc = readers.parse_bytes(
        "invalid.ies",
        make_ies(numeric_data=numeric_data)
    )

    assert not doc.tables
    assert "count" in doc.note.lower()


def test_ies_invalid_content():

    doc = readers.parse_bytes(
        "invalid.ies",
        b"\x00\xff\x00\xff"
    )

    assert doc.kind == "binary"


def test_ies_uppercase_extension():

    doc = readers.parse_bytes(
        "FIXTURE.IES",
        make_ies()
    )

    assert doc.kind == "ies"


def test_ies_nonfinite_value():

    numeric_data = """
1 1000 1 3 2 1 2 1 1 0
1 1 12
0 45 90
0 90
100 NaN 0
80 50 0
"""

    doc = readers.parse_bytes(
        "invalid.ies",
        make_ies(numeric_data=numeric_data)
    )

    assert not doc.tables
    assert "non-finite" in doc.note.lower()