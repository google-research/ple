"""Structured DXF engineering drawing reader."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import math
import re

from ple_core.types import Doc


# Common DXF insertion units
UNITS = {
    0: "Unitless",
    1: "Inches",
    2: "Feet",
    3: "Miles",
    4: "Millimeters",
    5: "Centimeters",
    6: "Meters",
    7: "Kilometers",
    8: "Microinches",
    9: "Mils",
    10: "Yards",
}


def _number(value) -> str:
    """Convert a CAD numeric value to readable text."""

    return format(float(value), ".15g")


def _point(value) -> str:
    """Convert a CAD coordinate to readable text."""

    return "(" + ", ".join(
        _number(v) for v in value
    ) + ")"


def _table_text(rows: list[list[str]]) -> str:
    """Render structured rows as readable text."""

    return "\n".join(
        " | ".join(row)
        for row in rows
    )


def _layer(entity) -> str:

    return entity.dxf.get("layer", "0")


def _handle(entity) -> str:

    return str(entity.dxf.get("handle", "") or "")


def _annotation(entity) -> str:
    """Extract text from supported annotation entities."""

    kind = entity.dxftype()

    if kind == "MTEXT":
        return entity.plain_text()

    if kind in ("TEXT", "ATTRIB", "ATTDEF"):
        return entity.dxf.text

    return ""


def _geometry(entity) -> str:
    """Describe supported CAD geometry."""

    kind = entity.dxftype()

    if kind == "LINE":

        return (
            f"Start={_point(entity.dxf.start)}; "
            f"End={_point(entity.dxf.end)}"
        )

    if kind == "LWPOLYLINE":

        vertices = [
            _point(point)
            for point in entity.vertices_in_wcs()
        ]

        bulges = [
            _number(bulge)
            for _, _, bulge in entity.get_points("xyb")
        ]

        return (
            f"Vertices={'; '.join(vertices)}; "
            f"Closed={entity.closed}; "
            f"Bulges={', '.join(bulges)}"
        )

    if kind == "POLYLINE":

        vertices = [
            _point(point)
            for point in entity.points_in_wcs()
        ]

        return (
            f"Vertices={'; '.join(vertices)}; "
            f"Closed={entity.is_closed}"
        )

    if kind == "CIRCLE":

        center = entity.ocs().to_wcs(
            entity.dxf.center
        )

        return (
            f"Center={_point(center)}; "
            f"Radius={_number(entity.dxf.radius)}; "
            f"Extrusion={_point(entity.dxf.extrusion)}"
        )

    if kind == "ARC":

        center = entity.ocs().to_wcs(
            entity.dxf.center
        )

        return (
            f"Center={_point(center)}; "
            f"Radius={_number(entity.dxf.radius)}; "
            f"Start angle={_number(entity.dxf.start_angle)}; "
            f"End angle={_number(entity.dxf.end_angle)}; "
            f"Extrusion={_point(entity.dxf.extrusion)}"
        )

    if kind == "INSERT":

        return (
            f"Block={entity.dxf.name}; "
            f"Insertion={_point(entity.dxf.insert)}; "
            f"Rotation={_number(entity.dxf.rotation)}; "
            f"Scale={_point((entity.dxf.xscale, entity.dxf.yscale, entity.dxf.zscale))}"
        )

    if kind == "DIMENSION":

        return (
            f"Measurement={entity.get_measurement()}; "
            f"Text={entity.dxf.text}"
        )

    if kind == "POINT":

        return (
            f"Location={_point(entity.dxf.location)}"
        )

    return ""

def _annotation_position(entity) -> str:
    """Return annotation insertion coordinates."""

    kind = entity.dxftype()

    if kind == "MTEXT":
        return _point(entity.dxf.insert)

    if kind in ("TEXT", "ATTRIB", "ATTDEF"):

        position = entity.ocs().to_wcs(
            entity.dxf.insert
        )

        return _point(position)

    return ""


def _category(layer: str) -> str:
    """Classify known engineering annotation layers."""

    categories = {
        "G-TBLK": "Drawing title and revision",
        "G-NOTE": "Engineering note",
        "P-LINE-TAG": "Pipe line tag",
        "P-EQUIP-TAG": "Equipment tag",
        "P-TIEIN": "Tie-in tag",
    }

    return categories.get(
        layer.upper(),
        "Other annotation"
    )


def _distance(a, b) -> float:

    return math.dist(
        tuple(float(v) for v in a),
        tuple(float(v) for v in b)
    )


def _tiein_candidates(entities):
    """Find nearby tie-in labels and circular symbols.

    These are spatial candidates, not verified
    engineering connectivity.
    """

    circles = [
        entity
        for entity in entities
        if entity.dxftype() == "CIRCLE"
        and _layer(entity).upper() == "P-TIEIN"
    ]

    labels = [
        entity
        for entity in entities
        if entity.dxftype() == "TEXT"
        and _layer(entity).upper() == "P-TIEIN"
    ]

    rows = []

    for label in labels:

        if not circles:
            continue

        position = label.ocs().to_wcs(
            label.dxf.insert
        )

        ranked = sorted(
            (
                (
                    _distance(
                        position,
                        circle.ocs().to_wcs(
                            circle.dxf.center
                        )
                    ),
                    _handle(circle),
                    circle
                )
                for circle in circles
            ),
            key=lambda item: (item[0], item[1])
        )

        distance, handle, circle = ranked[0]

        center = circle.ocs().to_wcs(
            circle.dxf.center
        )

        rows.append([
            label.dxf.text,
            _handle(label),
            handle,
            _point(center),
            _number(distance),
            "Nearest symbol candidate"
        ])

    return rows


def parse_dxf(name: str, data: bytes) -> Doc:
    """Parse DXF bytes into the existing Doc contract."""

    import ezdxf

    # Supports ASCII and binary DXF through ezdxf.
    # Temporary file is removed automatically.
    with TemporaryDirectory() as temp_dir:

        path = Path(temp_dir) / "drawing.dxf"
        path.write_bytes(data)

        drawing = ezdxf.readfile(path)

    parts = []
    notes = []
    tables = []

    entity_counts = Counter()
    layer_counts = Counter()
    unsupported = Counter()

    annotation_rows = [[
        "Layout",
        "Handle",
        "Layer",
        "Category",
        "Position",
        "Text"
    ]]

    geometry_rows = [[
        "Layout",
        "Handle",
        "Layer",
        "Entity",
        "Geometry"
    ]]

    tiein_rows = [[
        "Layout",
        "Tie-in tag",
        "Label handle",
        "Symbol handle",
        "Symbol center",
        "Distance",
        "Relationship"
    ]]

    all_annotations = []
    revision_rows = []

    units = drawing.units

    unit_name = UNITS.get(
        units,
        f"Unknown or other unit code {units}"
    )

    parts.append(f"=== DXF drawing: {name} ===")

    parts.append(
        f"DXF version: {drawing.dxfversion}"
    )

    parts.append(
        f"Drawing units: {unit_name} (code {units})"
    )

    # Process modelspace and paperspace layouts.
    for layout in drawing.layouts:

        entities = list(layout)

        parts.append(
            f"Layout: {layout.name}; "
            f"Entities: {len(entities)}"
        )

        for entity in entities:

            kind = entity.dxftype()
            layer = _layer(entity)
            handle = _handle(entity)

            entity_counts[kind] += 1
            layer_counts[layer] += 1

            try:

                if kind in (
                    "TEXT", "MTEXT",
                    "ATTRIB", "ATTDEF"
                ):

                    text = _annotation(entity)

                    row = [
                        layout.name,
                        handle,
                        layer,
                        _category(layer),
                        _annotation_position(entity),
                        text
                    ]

                    annotation_rows.append(row)
                    all_annotations.append(text)

                    if layer.upper() == "G-TBLK":
                        revision_rows.append(row)

                else:

                    geometry = _geometry(entity)

                    if geometry:

                        geometry_rows.append([
                            layout.name,
                            handle,
                            layer,
                            kind,
                            geometry
                        ])

                    else:

                        unsupported[kind] += 1

                    # Extract attached block attributes.
                    if kind == "INSERT":

                        for attribute in entity.attribs:

                            text = (
                                f"{attribute.dxf.tag}="
                                f"{attribute.dxf.text}"
                            )

                            annotation_rows.append([
                                layout.name,
                                _handle(attribute),
                                _layer(attribute),
                                "Block attribute",
                                _annotation_position(attribute),
                                text
                            ])

                            all_annotations.append(text)

            except Exception as exc:

                notes.append(
                    f"Entity {handle} ({kind}) "
                    f"extraction failed: "
                    f"{type(exc).__name__}: {exc}"
                )

        for row in _tiein_candidates(entities):

            tiein_rows.append([
                layout.name
            ] + row)

    # Identify explicitly superseded drawings.
    status_pattern = re.compile(
        r"\bSUPERSEDED\b|\bDO NOT USE\b",
        re.IGNORECASE
    )

    status_warnings = [
        text
        for text in all_annotations
        if status_pattern.search(text)
    ]

    if status_pattern.search(name):

        status_warnings.insert(
            0,
            f"Filename indicates superseded status: {name}"
        )

    if status_warnings:

        parts.insert(
            1,
            "WARNING: Superseded or restricted-use "
            "drawing indication detected.\n"
            + "\n".join(status_warnings)
        )

        notes.append(
            "Superseded or restricted-use drawing "
            "indication detected."
        )

    # Drawing title and revision information
    if revision_rows:

        parts.append(
            "\n=== Drawing title and revision ==="
        )

        parts.extend(
            row[-1]
            for row in revision_rows
        )

    # Entity summary
    parts.append("\n=== Entity counts ===")

    parts.extend(
        f"{kind}: {count}"
        for kind, count in entity_counts.most_common()
    )

    # Layer summary
    parts.append("\n=== Layer counts ===")

    parts.extend(
        f"{layer}: {count}"
        for layer, count in layer_counts.most_common()
    )

    # Prioritize engineering annotations before geometry.
    if len(annotation_rows) > 1:

        parts.append(
            "\n=== Engineering annotations ==="
        )

        parts.append(
            _table_text(annotation_rows)
        )

        tables.append(annotation_rows)

    # Candidate tie-in relationships
    if len(tiein_rows) > 1:

        parts.append(
            "\n=== Candidate tie-in relationships ==="
        )

        parts.append(
            _table_text(tiein_rows)
        )

        tables.append(tiein_rows)

    # Geometry details
    if len(geometry_rows) > 1:

        parts.append(
            "\n=== Drawing geometry ==="
        )

        parts.append(
            _table_text(geometry_rows)
        )

        tables.append(geometry_rows)

    # Named block definitions
    block_rows = [["Block", "Entity count"]]

    for block in drawing.blocks:

        if block.name.startswith("*"):
            continue

        block_rows.append([
            block.name,
            str(len(block))
        ])

    if len(block_rows) > 1:

        parts.append(
            "\n=== Named block definitions ==="
        )

        parts.append(
            _table_text(block_rows)
        )

    if unsupported:

        notes.append(
            "Unsupported geometry types: "
            + ", ".join(
                f"{kind} ({count})"
                for kind, count in unsupported.items()
            )
        )

    notes.append(
        "Coordinates are drawing coordinates, "
        "not verified physical pipe lengths."
    )

    notes.append(
        "Spatial candidates do not establish "
        "physical or hydraulic connectivity."
    )

    if entity_counts.get("INSERT"):

        notes.append(
            "Block references and attributes extracted; "
            "nested block geometry not expanded."
        )

    return Doc(
        name,
        "dxf",
        "\n".join(parts),
        tables=tables,
        note=" ".join(notes)
    )