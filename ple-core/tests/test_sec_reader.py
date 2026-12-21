import pytest

from ple_core import readers


def make_sec(content, encoding="utf-8"):
    xml = (
        f'<?xml version="1.0" encoding="{encoding}"?>'
        f"<SEC>{content}</SEC>"
    )

    return xml.encode(encoding)


def test_sec_windows_encoding():
    data = make_sec(
        "<STL>Cable specifications</STL>"
        "<TXT>Temperature: 90 °C – approved.</TXT>",
        encoding="windows-1252"
    )

    doc = readers.parse_bytes("test.SEC", data)

    assert doc.kind == "sec"
    assert "90 °C" in doc.text
    assert "–" in doc.text


def test_sec_section_hierarchy():
    data = make_sec("""
    <SCN>SECTION 12 34 56</SCN>
    <STL>Engineering specification</STL>
    <PRT>
        <TTL>PART 1 GENERAL</TTL>
        <SPT>
            <TTL>REFERENCES</TTL>
            <SPT>
                <TTL>Additional references</TTL>
                <TXT>Preserve this requirement.</TXT>
            </SPT>
        </SPT>
    </PRT>
    """)

    doc = readers.parse_bytes("test.sec", data)

    assert doc.kind == "sec"
    assert "PART 1 GENERAL" in doc.text
    assert "1.1" in doc.text
    assert "1.1.1" in doc.text
    assert "Preserve this requirement." in doc.text

    assert (
        doc.text.index("PART 1 GENERAL")
        < doc.text.index("REFERENCES")
        < doc.text.index("Additional references")
    )


def test_sec_guide_notes():
    data = make_sec("""
    <NTE>
        <NPR>Designer must choose an option.</NPR>
    </NTE>
    <TXT>Provide approved equipment.</TXT>
    """)

    doc = readers.parse_bytes("test.sec", data)

    assert "GUIDE NOTE" in doc.text
    assert "Designer must choose an option." in doc.text
    assert "END GUIDE NOTE" in doc.text
    assert "Provide approved equipment." in doc.text


def test_sec_tailoring_and_units():
    data = make_sec("""
    <TXT>
        Provide
        <MET>25 mm</MET>
        <ENG>1 inch</ENG>
        clearance.
        <TAI OPT="OPTION-A">Special requirement</TAI>
        [alternative]
    </TXT>
    """)

    doc = readers.parse_bytes("test.sec", data)

    assert "25 mm" in doc.text
    assert "1 inch" in doc.text
    assert "OPTION-A" in doc.text
    assert "Special requirement" in doc.text
    assert "[alternative]" in doc.text


def test_sec_references_and_links():
    data = make_sec("""
    <REF>
        <ORG>Standards organization</ORG>
        <RID>STANDARD-001</RID>
        <RTL>Technical reference</RTL>
    </REF>
    <TXT>
        See <SRF>12 34 56</SRF>.
        <URL HREF="https://example.com/reference">
            Reference link
        </URL>
    </TXT>
    """)

    doc = readers.parse_bytes("test.sec", data)

    assert "STANDARD-001" in doc.text
    assert "Technical reference" in doc.text
    assert "12 34 56" in doc.text
    assert "https://example.com/reference" in doc.text


def test_sec_tables_and_cell_positions():
    data = make_sec("""
    <TAB><WBK>
        <TDA COLUMNCOUNT="2" ROWCOUNT="2">
            <ROW>
                <CEL MERGEDOWN="1">
                    <DTA>Equipment</DTA>
                </CEL>
                <CEL>
                    <DTA>Rating</DTA>
                </CEL>
            </ROW>
            <ROW>
                <CEL INDEX="2">
                    <DTA>225 kVA</DTA>
                </CEL>
            </ROW>
        </TDA>
    </WBK></TAB>
    """)

    doc = readers.parse_bytes("table.sec", data)

    assert doc.kind == "sec"
    assert len(doc.tables) == 1

    assert doc.tables[0] == [
        ["Equipment", "Rating"],
        ["", "225 kVA"]
    ]

    assert "MERGEDOWN=1" in doc.text


def test_sec_lists():
    data = make_sec("""
    <OLG>
        <OLI>First requirement</OLI>
        <OLI>Second requirement</OLI>
    </OLG>
    """)

    doc = readers.parse_bytes("test.sec", data)

    assert "First requirement" in doc.text
    assert "Second requirement" in doc.text


def test_sec_malformed_xml():
    doc = readers.parse_bytes(
        "broken.sec",
        b"<SEC><TXT>Incomplete"
    )

    assert doc.kind == "binary"
    assert doc.note


def test_sec_wrong_root():
    doc = readers.parse_bytes(
        "wrong.sec",
        b"<OTHER>Not a SEC document</OTHER>"
    )

    assert doc.kind == "binary"


@pytest.mark.parametrize(
    "encoding",
    ["utf-8", "utf-16"]
)
def test_sec_rejects_doctype(encoding):
    data = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE SEC [<!ENTITY x "unsafe">]>'
        '<SEC><TXT>&x;</TXT></SEC>'
    ).encode(encoding)

    doc = readers.parse_bytes(
        "unsafe.sec", data
    )

    assert doc.kind == "binary"
    assert "DOCTYPE" in doc.note


def test_sec_empty_document():
    doc = readers.parse_bytes(
        "empty.sec",
        b"<SEC/>"
    )

    assert doc.kind == "sec"
    assert doc.text == ""