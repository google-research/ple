from types import SimpleNamespace

import pytest
import xlrd

from ple_core import readers


def make_cell(value, ctype):
    return SimpleNamespace(
        value=value,
        ctype=ctype
    )


class FakeSheet:

    def __init__(
        self,
        rows,
        name="Engineering Data",
        visibility=0,
        merged_cells=None
    ):
        self.name = name
        self.rows = rows
        self.nrows = len(rows)
        self.ncols = max(
            (len(row) for row in rows),
            default=0
        )
        self.visibility = visibility
        self.merged_cells = merged_cells or []

    def cell(self, r, c):
        return self.rows[r][c]


class FakeWorkbook:

    def __init__(self, sheets):
        self._sheets = sheets
        self.nsheets = len(sheets)
        self.datemode = 0
        self.biff_version = 80
        self.closed = False

    def sheets(self):
        return self._sheets

    def release_resources(self):
        self.closed = True


def mock_workbook(monkeypatch, sheets):

    wb = FakeWorkbook(sheets)

    monkeypatch.setattr(
        xlrd,
        "open_workbook",
        lambda **kwargs: wb
    )

    return wb


def test_xls_basic_values(monkeypatch):

    sheet = FakeSheet([
        [
            make_cell("Station", xlrd.XL_CELL_TEXT),
            make_cell("AFI", xlrd.XL_CELL_TEXT)
        ],
        [
            make_cell("Alabama", xlrd.XL_CELL_TEXT),
            make_cell(125.5, xlrd.XL_CELL_NUMBER)
        ]
    ])

    mock_workbook(monkeypatch, [sheet])

    doc = readers.parse_bytes("data.xls", b"fake")

    assert doc.kind == "xls"
    assert len(doc.tables) == 1
    assert "Alabama" in doc.text
    assert doc.tables[0][1][1] == "125.5"


def test_xls_multiple_sheets(monkeypatch):

    sheets = [
        FakeSheet(
            [[make_cell("Sheet A data", xlrd.XL_CELL_TEXT)]],
            name="Sheet A"
        ),
        FakeSheet(
            [[make_cell("Sheet B data", xlrd.XL_CELL_TEXT)]],
            name="Sheet B"
        )
    ]

    mock_workbook(monkeypatch, sheets)

    doc = readers.parse_bytes("multi.xls", b"fake")

    assert doc.kind == "xls"
    assert len(doc.tables) == 2
    assert "Sheet A" in doc.text
    assert "Sheet B" in doc.text


def test_xls_empty_cells(monkeypatch):

    sheet = FakeSheet([
        [
            make_cell("Station", xlrd.XL_CELL_TEXT),
            make_cell("", xlrd.XL_CELL_EMPTY),
            make_cell(25.5, xlrd.XL_CELL_NUMBER)
        ]
    ])

    mock_workbook(monkeypatch, [sheet])

    doc = readers.parse_bytes("empty.xls", b"fake")

    assert doc.tables[0][0] == [
        "Station", "", "25.5"
    ]


def test_xls_blank_rows(monkeypatch):

    sheet = FakeSheet([
        [make_cell("First", xlrd.XL_CELL_TEXT)],
        [make_cell("", xlrd.XL_CELL_BLANK)],
        [make_cell("Third", xlrd.XL_CELL_TEXT)]
    ])

    mock_workbook(monkeypatch, [sheet])

    doc = readers.parse_bytes("rows.xls", b"fake")

    assert len(doc.tables[0]) == 3
    assert doc.tables[0][1] == [""]
    assert doc.tables[0][2] == ["Third"]


def test_xls_dates(monkeypatch):

    sheet = FakeSheet([
        [make_cell(2, xlrd.XL_CELL_DATE)]
    ])

    mock_workbook(monkeypatch, [sheet])

    doc = readers.parse_bytes("date.xls", b"fake")

    assert "1900-01-02" in doc.tables[0][0][0]


@pytest.mark.parametrize(
    "value, expected",
    [(1, "TRUE"), (0, "FALSE")]
)
def test_xls_boolean(monkeypatch, value, expected):

    sheet = FakeSheet([
        [make_cell(value, xlrd.XL_CELL_BOOLEAN)]
    ])

    mock_workbook(monkeypatch, [sheet])

    doc = readers.parse_bytes("bool.xls", b"fake")

    assert doc.tables[0][0][0] == expected


def test_xls_error_cell(monkeypatch):

    sheet = FakeSheet([
        [make_cell(7, xlrd.XL_CELL_ERROR)]
    ])

    mock_workbook(monkeypatch, [sheet])

    doc = readers.parse_bytes("error.xls", b"fake")

    assert doc.tables[0][0][0] == "#DIV/0!"


def test_xls_merged_cells(monkeypatch):

    sheet = FakeSheet(
        [
            [
                make_cell("Heading", xlrd.XL_CELL_TEXT),
                make_cell("", xlrd.XL_CELL_EMPTY)
            ]
        ],
        merged_cells=[(0, 1, 0, 2)]
    )

    mock_workbook(monkeypatch, [sheet])

    doc = readers.parse_bytes("merged.xls", b"fake")

    assert "A1:B1" in doc.text
    assert doc.tables[0][0][0] == "Heading"


def test_xls_hidden_sheet(monkeypatch):

    sheet = FakeSheet(
        [[make_cell("Hidden data", xlrd.XL_CELL_TEXT)]],
        visibility=1
    )

    mock_workbook(monkeypatch, [sheet])

    doc = readers.parse_bytes("hidden.xls", b"fake")

    assert "hidden" in doc.text.lower()
    assert "Hidden data" in doc.text


def test_xls_large_workbook(monkeypatch):

    sheet = FakeSheet([
        [make_cell(f"Station-{i}", xlrd.XL_CELL_TEXT)]
        for i in range(3257)
    ])

    mock_workbook(monkeypatch, [sheet])

    doc = readers.parse_bytes("large.xls", b"fake")

    assert doc.kind == "xls"
    assert len(doc.tables[0]) == 3257
    assert doc.tables[0][-1][0] == "Station-3256"


def test_xls_resource_cleanup(monkeypatch):

    sheet = FakeSheet([
        [make_cell("Data", xlrd.XL_CELL_TEXT)]
    ])

    wb = mock_workbook(monkeypatch, [sheet])

    readers.parse_bytes("cleanup.xls", b"fake")

    assert wb.closed


def test_xls_corrupted_file():

    doc = readers.parse_bytes(
        "corrupted.xls",
        b"invalid excel workbook"
    )

    assert doc.kind == "binary"
    assert doc.note