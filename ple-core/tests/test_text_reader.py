import codecs

import pytest

from ple_core import readers


@pytest.mark.parametrize(
    "encoding",
    [
        "utf-8",
        "utf-8-sig",
        "utf-16",
        "utf-32",
        "cp1252"
    ]
)
def test_text_reader_encodings(encoding):

    text = "Temperature: 90 °C – inspected."

    doc = readers.parse_bytes(
        "report.txt",
        text.encode(encoding)
    )

    assert doc.kind == "text"
    assert doc.text == text


def test_text_reader_utf16_big_endian():

    text = "Pressure: 127.5 psig"

    data = (
        codecs.BOM_UTF16_BE
        + text.encode("utf-16-be")
    )

    doc = readers.parse_bytes(
        "report.txt", data
    )

    assert doc.kind == "text"
    assert doc.text == text


def test_text_reader_source_code():

    text = (
        "def calculate():\r\n"
        "    # Example calculation\r\n"
        "    return 25 * 4\r\n"
    )

    doc = readers.parse_bytes(
        "calculation.py",
        text.encode("utf-8")
    )

    assert doc.kind == "text"
    assert doc.text == text


def test_text_reader_json_preserved():

    text = '{"pressure": 127.5, "unit": "psi"}'

    doc = readers.parse_bytes(
        "config.json", text.encode()
    )

    assert doc.kind == "text"
    assert doc.text == text


def test_text_reader_unknown_extension():

    doc = readers.parse_bytes(
        "README",
        b"Engineering project documentation"
    )

    assert doc.kind == "text"
    assert doc.text == "Engineering project documentation"


def test_text_reader_empty_file():

    doc = readers.parse_bytes(
        "empty.txt", b""
    )

    assert doc.kind == "text"
    assert doc.text == ""


def test_text_reader_binary_content():

    doc = readers.parse_bytes(
        "broken.txt",
        b"\x00\x01\x02\x03\x00"
    )

    assert doc.kind == "binary"


def test_text_reader_invalid_bom():

    doc = readers.parse_bytes(
        "broken.txt",
        codecs.BOM_UTF16_LE + b"\xff"
    )

    assert doc.kind == "binary"