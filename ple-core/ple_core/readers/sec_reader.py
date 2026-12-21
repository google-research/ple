"""SpecsIntact SEC specification reader (owner: P3)."""

from __future__ import annotations

import re
from collections import defaultdict
import xml.etree.ElementTree as ET

from ple_core.types import Doc


MAX_SEC_BYTES = 10_000_000
MAX_COLUMNS = 256
MAX_GRID_CELLS = 200_000


class _SafeTreeBuilder(ET.TreeBuilder):
    """Reject document type declarations and XML entities."""

    def doctype(self, name, pubid, system):
        raise ValueError(
            "DOCTYPE declarations are not allowed"
        )


def _tag(element) -> str:
    """Return the local XML tag name."""

    return element.tag.rsplit("}", 1)[-1].upper()


def _clean(text: str) -> str:
    """Normalize whitespace without removing paragraphs."""

    lines = [
        " ".join(line.split())
        for line in text.splitlines()
    ]

    text = "\n".join(lines)

    return re.sub(
        r"\n{3,}", "\n\n", text
    ).strip()


def _block(text: str) -> str:
    return "\n\n" + text + "\n\n"


class _SECReader:

    def __init__(self):

        self.tables = []
        self.part_number = 0
        self.section_counts = defaultdict(int)
        self.grid_cells = 0
        self.notes = []

    def contents(
        self,
        element,
        path=()
    ) -> str:

        pieces = [element.text or ""]

        parent_tag = _tag(element)

        for child in element:

            child_tag = _tag(child)

            # Preserve specification heading hierarchy.
            if (
                child_tag == "TTL"
                and parent_tag in ("PRT", "SPT")
            ):

                title = _clean(
                    self.contents(child, path)
                )

                if parent_tag == "PRT":

                    pieces.append(
                        _block(f"## {title}")
                    )

                else:

                    number = ".".join(
                        str(i) for i in path
                    )

                    level = min(
                        6, len(path) + 1
                    )

                    heading = "#" * level

                    pieces.append(
                        _block(
                            f"{heading} "
                            f"[Reader section {number}] "
                            f"{title}"
                        )
                    )

            # Keep reference identifiers and titles separate.
            elif (
                parent_tag == "REF"
                and child_tag == "RID"
            ):

                pieces.append(
                    "\n"
                    + self.contents(child, path)
                )

            elif (
                parent_tag == "REF"
                and child_tag == "RTL"
            ):

                pieces.append(
                    " "
                    + self.contents(child, path)
                )

            else:

                pieces.append(
                    self.render(child, path)
                )

            # Preserve text following inline XML elements.
            pieces.append(child.tail or "")

        return "".join(pieces)

    def table(self, element, path) -> str:

        rows = []
        merge_notes = []

        self.tables.append(rows)

        table_number = len(self.tables)

        declared_columns = int(
            element.get("COLUMNCOUNT", "0")
        )

        if not 0 <= declared_columns <= MAX_COLUMNS:
            raise ValueError(
                "Unsupported SEC table width"
            )

        for row_element in element:

            if _tag(row_element) != "ROW":
                continue

            row = []

            row_number = len(rows) + 1

            for cell in row_element:

                if _tag(cell) != "CEL":
                    continue

                # SpecsIntact may omit cells and use INDEX
                # to indicate their explicit position.
                index = int(
                    cell.get(
                        "INDEX",
                        str(len(row) + 1)
                    )
                )

                if not 1 <= index <= MAX_COLUMNS:
                    raise ValueError(
                        "Invalid SEC cell index"
                    )

                if index <= len(row):
                    raise ValueError(
                        "Overlapping SEC cell positions"
                    )

                while len(row) < index - 1:
                    row.append("")

                value = _clean(
                    self.contents(cell, path)
                )

                row.append(value)

                # Preserve source merge metadata without
                # inventing or duplicating merged values.
                for key, val in cell.attrib.items():

                    if "MERGE" in key.upper():

                        merge_notes.append(
                            f"Row {row_number}, "
                            f"column {index}: "
                            f"{key}={val}"
                        )

            rows.append(row)

        width = max(
            [declared_columns]
            + [len(row) for row in rows]
        )

        self.grid_cells += len(rows) * width

        if self.grid_cells > MAX_GRID_CELLS:
            raise ValueError(
                "SEC table safety limit exceeded"
            )

        # Preserve empty cell positions.
        for row in rows:
            row.extend(
                [""] * (width - len(row))
            )

        lines = [
            f"=== table {table_number} ==="
        ]

        for row in rows:

            lines.append(
                " | ".join(
                    " ".join(cell.split())
                    for cell in row
                )
            )

        if merge_notes:

            lines.append(
                "Source merged-cell metadata:"
            )

            lines.extend(merge_notes)

        declared_rows = element.get("ROWCOUNT")

        if declared_rows is not None:

            if int(declared_rows) != len(rows):

                self.notes.append(
                    f"Table {table_number}: "
                    "declared and extracted row counts "
                    "differ."
                )

        return _block("\n".join(lines))

    def render(
        self,
        element,
        path=()
    ) -> str:

        tag = _tag(element)

        # Preserve document parts.
        if tag == "PRT":

            self.part_number += 1

            return _block(
                self.contents(
                    element,
                    (self.part_number,)
                )
            )

        # Preserve nested specification sections.
        if tag == "SPT":

            self.section_counts[path] += 1

            section_path = path + (
                self.section_counts[path],
            )

            return _block(
                self.contents(
                    element,
                    section_path
                )
            )

        if tag == "TDA":

            return self.table(
                element, path
            )

        if tag in ("BRK", "BRL", "PGE"):

            return "\n"

        body = self.contents(
            element, path
        )

        # Guide notes must not be confused with
        # approved project requirements.
        if tag == "NTE":

            return _block(
                "[GUIDE NOTE]\n"
                + body
                + "\n[END GUIDE NOTE]"
            )

        # Tailored requirements remain conditional.
        if tag == "TAI":

            option = element.get(
                "OPT", "unspecified"
            )

            return (
                f" [TAILORING OPTION: {option}] "
                + body
                + " [END TAILORING] "
            )

        # Preserve both unit alternatives.
        if tag in ("ENG", "MET"):

            return (
                f" [{tag}: {body.strip()}] "
            )

        # Preserve source links without accessing them.
        if tag == "URL":

            href = element.get("HREF", "")

            if href:

                return (
                    body
                    + f" ({href})"
                )

            return body

        if tag == "MTA":

            name = element.get("NAME", "")
            value = element.get("CONTENT", "")

            return _block(
                f"Metadata {name}: {value}"
                + (f" {body}" if body.strip() else "")
            )

        if tag == "SCN":
            return _block(f"# {body.strip()}")

        if tag == "STL":
            return _block(f"# {body.strip()}")

        if tag == "DTE":
            return _block(f"Date: {body.strip()}")

        if tag == "OLI":
            return _block(f"- {body.strip()}")

        if tag in (
            "TXT", "NPR", "TTL", "ITM",
            "LST", "ORG", "REF", "HDR",
            "TAB", "OLG"
        ):

            return _block(body)

        if tag in ("SPS", "SBS"):

            # Retain source formatting markers rather
            # than silently lose their meaning.
            return f"[{tag}: {body.strip()}]"

        # Unknown and inline tags:
        # preserve their textual content.
        return body


def parse_sec(
    name: str,
    data: bytes
) -> Doc:

    """Parse a SpecsIntact SEC XML document."""

    if len(data) > MAX_SEC_BYTES:

        raise ValueError(
            "SEC file exceeds parsing safety limit"
        )

    parser = ET.XMLParser(
        target=_SafeTreeBuilder()
    )

    # Parse original bytes so XML encoding is respected.
    root = ET.fromstring(
        data,
        parser=parser
    )

    if _tag(root) != "SEC":

        raise ValueError(
            "Not a SpecsIntact SEC document"
        )

    reader = _SECReader()

    text = _clean(
        reader.render(root)
    )

    notes = [
        "SpecsIntact SEC guide specification.",
        "Section paths are reader-generated from "
        "XML hierarchy, not official rendered "
        "clause numbering.",
        "Guide notes, bracketed alternatives and "
        "tailoring options are not automatically "
        "approved project requirements."
    ]

    notes.extend(reader.notes)

    return Doc(
        name,
        "sec",
        text,
        tables=reader.tables,
        note=" ".join(notes)
    )