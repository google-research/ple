"""Legacy Excel (.xls) document reader."""

from __future__ import annotations

from typing import Any

from ple_core.types import Doc


def _column_name(index: int) -> str:
    """Convert zero-based column index into Excel column name."""

    result = ""
    index += 1

    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result

    return result


def _format_cell(cell: Any, datemode: int) -> str:
    """Convert an XLS cell into a text representation."""

    import xlrd

    value = cell.value
    ctype = cell.ctype

    if ctype in (
        xlrd.XL_CELL_EMPTY,
        xlrd.XL_CELL_BLANK
    ):
        return ""

    if ctype == xlrd.XL_CELL_DATE:
        try:
            date = xlrd.xldate_as_datetime(
                value,
                datemode
            )
            return date.isoformat(sep=" ")

        except Exception:
            return f"{value} [Invalid Excel date]"

    if ctype == xlrd.XL_CELL_BOOLEAN:
        return "TRUE" if value else "FALSE"

    if ctype == xlrd.XL_CELL_ERROR:
        return xlrd.error_text_from_code.get(
            value,
            f"[Excel error: {value}]"
        )

    return "" if value is None else str(value)


def parse_xls(name: str, data: bytes) -> Doc:
    """Extract legacy Excel workbook content."""

    import xlrd

    workbook = xlrd.open_workbook(
        file_contents=data,
        formatting_info=True,
        on_demand=True
    )

    parts = []
    tables = []

    total_rows = 0
    total_cells = 0

    visibility_names = {
        0: "visible",
        1: "hidden",
        2: "very hidden"
    }

    try:
        for sheet in workbook.sheets():

            rows: list[list[str]] = []

            visibility = visibility_names.get(
                getattr(sheet, "visibility", 0),
                "unknown"
            )

            lines = [
                f"=== sheet: {sheet.name} "
                f"({sheet.nrows} rows, "
                f"{sheet.ncols} columns) ===",

                f"Visibility: {visibility}"
            ]

            # Preserve merged-cell ranges.
            merged_ranges = []

            for rlo, rhi, clo, chi in sheet.merged_cells:

                start = f"{_column_name(clo)}{rlo + 1}"
                end = f"{_column_name(chi - 1)}{rhi}"

                merged_ranges.append(
                    f"{start}:{end}"
                )

            if merged_ranges:
                lines.append(
                    "Merged cells: "
                    + ", ".join(merged_ranges)
                )

            # Preserve original Excel column positions.
            columns = [
                _column_name(c)
                for c in range(sheet.ncols)
            ]

            if columns:
                lines.append(
                    "Row | " + " | ".join(columns)
                )

            # Preserve every row and cell.
            for r in range(sheet.nrows):

                row = [
                    _format_cell(
                        sheet.cell(r, c),
                        workbook.datemode
                    )
                    for c in range(sheet.ncols)
                ]

                rows.append(row)

                lines.append(
                    f"{r + 1} | " + " | ".join(row)
                )

            tables.append(rows)
            parts.append("\n".join(lines))

            total_rows += sheet.nrows
            total_cells += sheet.nrows * sheet.ncols

        note = (
            f"Legacy Excel (BIFF {workbook.biff_version}). "
            f"Sheets: {workbook.nsheets}. "
            f"Rows: {total_rows}. "
            f"Cells: {total_cells}. "
            "Original cell positions preserved. "
            "Formula cells expose stored results only; "
            "original formula expressions are unavailable."
        )

        return Doc(
            name,
            "xls",
            "\n\n".join(parts),
            tables=tables,
            note=note
        )

    finally:
        workbook.release_resources()