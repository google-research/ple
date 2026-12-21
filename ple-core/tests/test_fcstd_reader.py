import io
import zipfile

from ple_core import readers


SAMPLE_XML = """
<Document SchemaVersion="4" ProgramVersion="1.0">
    <Properties Count="1">
        <Property name="Comment" type="App::PropertyString">
            <String value="Engineering model"/>
        </Property>
    </Properties>

    <Objects Count="1">
        <Object type="Part::Feature"
                name="WallAssembly"
                id="100"/>
    </Objects>

    <ObjectData Count="1">
        <Object name="WallAssembly">
            <Properties Count="5">

                <Property name="Width_mm"
                          type="App::PropertyFloat"
                          group="Wall"
                          doc="Overall width">
                    <Float value="1830.0"/>
                </Property>

                <Property name="Label"
                          type="App::PropertyString">
                    <String value="Test wall"/>
                </Property>

                <Property name="Visibility"
                          type="App::PropertyBool">
                    <Bool value="true"/>
                </Property>

                <Property name="Placement"
                          type="App::PropertyPlacement">
                    <PropertyPlacement Px="10"
                                       Py="20"
                                       Pz="30"/>
                </Property>

                <Property name="Shape"
                          type="Part::PropertyPartShape">
                    <Part file="wall.brp"/>
                </Property>

            </Properties>
        </Object>
    </ObjectData>
</Document>
"""


def make_fcstd(xml=SAMPLE_XML, include_document=True):

    buffer = io.BytesIO()

    with zipfile.ZipFile(
        buffer, "w", zipfile.ZIP_DEFLATED
    ) as archive:

        if include_document:
            archive.writestr("Document.xml", xml)

        archive.writestr(
            "GuiDocument.xml",
            "<GuiDocument/>"
        )

        archive.writestr(
            "wall.brp",
            b"Example geometry resource"
        )

    return buffer.getvalue()


def get_properties(doc):

    return {
        row[2]: row
        for row in doc.tables[1][1:]
    }


def test_fcstd_basic():

    doc = readers.parse_bytes(
        "model.FCStd",
        make_fcstd()
    )

    assert doc.kind == "fcstd"
    assert "WallAssembly" in doc.text
    assert "Part::Feature" in doc.text


def test_fcstd_object_declarations():

    doc = readers.parse_bytes(
        "model.FCStd",
        make_fcstd()
    )

    assert doc.tables[0][1] == [
        "WallAssembly",
        "Part::Feature",
        "100"
    ]


def test_fcstd_numeric_property():

    doc = readers.parse_bytes(
        "model.FCStd",
        make_fcstd()
    )

    props = get_properties(doc)

    assert props["Width_mm"][4] == "1830.0"


def test_fcstd_property_description():

    doc = readers.parse_bytes(
        "model.FCStd",
        make_fcstd()
    )

    props = get_properties(doc)

    assert props["Width_mm"][5] == "Wall"
    assert props["Width_mm"][6] == "Overall width"


def test_fcstd_string_property():

    doc = readers.parse_bytes(
        "model.FCStd",
        make_fcstd()
    )

    assert get_properties(doc)["Label"][4] == "Test wall"


def test_fcstd_boolean_property():

    doc = readers.parse_bytes(
        "model.FCStd",
        make_fcstd()
    )

    assert get_properties(doc)["Visibility"][4] == "true"


def test_fcstd_placement():

    doc = readers.parse_bytes(
        "model.FCStd",
        make_fcstd()
    )

    value = get_properties(doc)["Placement"][4]

    assert 'Px="10"' in value
    assert 'Py="20"' in value
    assert 'Pz="30"' in value


def test_fcstd_geometry_reference():

    doc = readers.parse_bytes(
        "model.FCStd",
        make_fcstd()
    )

    assert "wall.brp" in doc.text
    assert "geometry" in doc.note.lower()


def test_fcstd_document_metadata():

    doc = readers.parse_bytes(
        "model.FCStd",
        make_fcstd()
    )

    assert "Engineering model" in doc.text
    assert "SchemaVersion: 4" in doc.text


def test_fcstd_missing_document_xml():

    doc = readers.parse_bytes(
        "model.FCStd",
        make_fcstd(include_document=False)
    )

    assert doc.kind == "binary"


def test_fcstd_corrupted_archive():

    doc = readers.parse_bytes(
        "broken.FCStd",
        b"invalid archive"
    )

    assert doc.kind == "binary"


def test_fcstd_rejects_doctype():

    xml = """
    <!DOCTYPE Document [
        <!ENTITY example "expanded content">
    ]>
    <Document>&example;</Document>
    """

    doc = readers.parse_bytes(
        "unsafe.FCStd",
        make_fcstd(xml)
    )

    assert doc.kind == "binary"


def test_fcstd_oversized_xml(monkeypatch):

    from ple_core.readers import fcstd_reader

    monkeypatch.setattr(
        fcstd_reader,
        "MAX_XML_BYTES",
        10
    )

    doc = readers.parse_bytes(
        "large.FCStd",
        make_fcstd()
    )

    assert doc.kind == "binary"
    assert "limit" in doc.note.lower()