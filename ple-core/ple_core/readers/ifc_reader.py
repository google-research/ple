"""Schema-aware IFC/BIM document extraction."""

from __future__ import annotations

import json
from collections import Counter

from ple_core.types import Doc


MAX_INPUT_BYTES = 40_000_000
MAX_OBJECTS = 5_000
MAX_PROPERTIES = 50_000
MAX_RELATIONSHIPS = 20_000
MAX_ENTITY_ROWS = 30_000
MAX_GEOMETRY_ITEMS = 64
MAX_CELL_CHARS = 20_000


def _reference(entity):

    if entity is None:
        return ""

    return f"#{entity.id()}"


def _label(entity):

    if entity is None:
        return ""

    return (
        getattr(entity, "Name", None)
        or f"{entity.is_a()} {_reference(entity)}"
    )


def _normalise(value):
    """Convert IFC values to JSON-compatible values."""

    if value is None:
        return None

    if isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, dict):

        return {
            str(key): _normalise(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):

        return [
            _normalise(item)
            for item in value
        ]

    if hasattr(value, "is_a") and hasattr(value, "id"):

        if value.id():

            return {
                "reference": _reference(value),
                "type": value.is_a(),
            }

        return {
            "type": value.is_a(),
            "value": _normalise(
                getattr(value, "wrappedValue", str(value))
            ),
        }

    return str(value)


def _cell(value, limits):

    if value is None:

        text = ""

    elif isinstance(value, str):

        text = value

    else:

        text = json.dumps(
            _normalise(value),
            ensure_ascii=False,
            default=str,
        )

    if len(text) > MAX_CELL_CHARS:

        limits.add("long cell values")

        text = (
            text[:MAX_CELL_CHARS]
            + " [truncated]"
        )

    return text


def _preview(title, rows, limit=20):

    lines = [f"\n=== {title} ==="]

    for row in rows[:limit + 1]:

        lines.append(
            " | ".join(
                value[:300]
                for value in row
            )
        )

    remaining = len(rows) - limit - 1

    if remaining > 0:

        lines.append(
            f"[... {remaining} additional rows]"
        )

    return "\n".join(lines)


def _representation_summary(product, limits):
    """Extract stored representation parameters.

    Does not create meshes or reconstruct geometry.
    """

    representation = getattr(
        product,
        "Representation",
        None,
    )

    if representation is None:
        return []

    result = []

    for rep in representation.Representations:

        for item in rep.Items:

            if len(result) >= MAX_GEOMETRY_ITEMS:

                limits.add("geometry item count")

                return result

            info = {
                "id": _reference(item),
                "class": item.is_a(),
                "representation": getattr(
                    rep,
                    "RepresentationIdentifier",
                    None,
                ),
            }

            for attribute in (
                "Depth",
                "Radius",
                "InnerRadius",
                "StartParam",
                "EndParam",
            ):

                value = getattr(
                    item,
                    attribute,
                    None,
                )

                if value is not None:
                    info[attribute] = value

            profile = getattr(
                item,
                "SweptArea",
                None,
            )

            if profile is not None:

                profile_info = {
                    "id": _reference(profile),
                    "class": profile.is_a(),
                }

                for attribute in (
                    "ProfileName",
                    "XDim",
                    "YDim",
                    "Radius",
                    "OverallWidth",
                    "OverallDepth",
                    "WebThickness",
                    "FlangeThickness",
                    "WallThickness",
                ):

                    value = getattr(
                        profile,
                        attribute,
                        None,
                    )

                    if value is not None:

                        profile_info[attribute] = value

                info["profile"] = profile_info

            result.append(info)

    return result


def parse_ifc(name: str, data: bytes) -> Doc:

    if len(data) > MAX_INPUT_BYTES:

        return Doc(
            name,
            "text",
            data[:100_000].decode(
                "utf-8",
                "replace",
            ),
            note=(
                "IFC input exceeds parser byte limit. "
                "Only a source preview is provided."
            ),
        )

    source = data.decode(
        "utf-8-sig",
        "replace",
    )

    try:

        import ifcopenshell

        from ifcopenshell.util.element import (
            get_aggregate,
            get_container,
            get_material,
            get_psets,
            get_type,
        )

        from ifcopenshell.util.placement import (
            get_local_placement,
        )

        if not source.lstrip().startswith(
            "ISO-10303-21;"
        ):

            raise ValueError("Invalid IFC STEP header")

        model = ifcopenshell.file.from_string(
            source
        )

    except Exception as exc:

        return Doc(
            name,
            "text",
            source,
            note=(
                "IFC parsing failed; original source "
                f"preserved: {type(exc).__name__}: {exc}"
            ),
        )

    limits = set()
    errors = []

    counts = Counter()

    entity_rows = [
        ["STEP ID", "Class", "STEP record"]
    ]

    relationship_rows = [
        ["STEP ID", "Class", "STEP record"]
    ]

    for entity in model:

        kind = entity.is_a()

        counts[kind] += 1

        if len(entity_rows) - 1 < MAX_ENTITY_ROWS:

            entity_rows.append([
                _reference(entity),
                kind,
                _cell(str(entity), limits),
            ])

        else:

            limits.add("entity row count")

        if entity.is_a("IfcRelationship"):

            if (
                len(relationship_rows) - 1
                < MAX_RELATIONSHIPS
            ):

                relationship_rows.append([
                    _reference(entity),
                    kind,
                    _cell(str(entity), limits),
                ])

            else:

                limits.add("relationship count")

    count_rows = [
        ["IFC class", "Count"]
    ] + [
        [kind, str(count)]
        for kind, count in counts.most_common()
    ]

    object_rows = [[
        "STEP ID",
        "Class",
        "Name",
        "GlobalId",
        "Parent STEP ID",
        "Parent",
        "Type",
        "Material",
        "Placement XYZ",
        "Representation parameters",
    ]]

    property_rows = [[
        "Object STEP ID",
        "Object name",
        "Property set",
        "Property set ID",
        "Property",
        "Value",
    ]]

    objects = (
        model.by_type("IfcProject")
        + model.by_type("IfcProduct")
    )

    def record_error(entity, field, exc):

        if len(errors) < 10:

            errors.append(
                f"{_reference(entity)} {field}: "
                f"{type(exc).__name__}: {exc}"
            )

    for product in objects:

        if len(object_rows) - 1 >= MAX_OBJECTS:

            limits.add("object count")

            break

        parent = None
        product_type = None
        material = None
        xyz = []
        geometry = []

        try:

            parent = get_container(product)

            if parent is None:

                parent = get_aggregate(product)

        except Exception as exc:

            record_error(product, "parent", exc)

        try:

            product_type = get_type(product)

            material = get_material(product)

        except Exception as exc:

            record_error(product, "type/material", exc)

        try:

            placement = getattr(
                product,
                "ObjectPlacement",
                None,
            )

            if (
                placement is not None
                and placement.is_a("IfcLocalPlacement")
            ):

                matrix = get_local_placement(
                    placement
                )

                xyz = [
                    float(matrix[index, 3])
                    for index in range(3)
                ]

        except Exception as exc:

            record_error(product, "placement", exc)

        try:

            geometry = _representation_summary(
                product,
                limits,
            )

        except Exception as exc:

            record_error(product, "representation", exc)

        object_rows.append([
            _reference(product),
            product.is_a(),
            _cell(
                getattr(product, "Name", None),
                limits,
            ),
            _cell(
                getattr(product, "GlobalId", None),
                limits,
            ),
            _reference(parent),
            _cell(_label(parent), limits),
            _cell(_label(product_type), limits),
            _cell(_label(material), limits),
            _cell(xyz, limits),
            _cell(geometry, limits),
        ])

        try:

            properties = get_psets(product)

            for pset_name, values in properties.items():

                if not isinstance(values, dict):
                    continue

                for key, value in values.items():

                    if key == "id":
                        continue

                    if (
                        len(property_rows) - 1
                        >= MAX_PROPERTIES
                    ):

                        limits.add("property count")

                        break

                    property_rows.append([
                        _reference(product),
                        _cell(
                            getattr(product, "Name", None),
                            limits,
                        ),
                        _cell(pset_name, limits),
                        _cell(values.get("id"), limits),
                        _cell(key, limits),
                        _cell(value, limits),
                    ])

                if (
                    len(property_rows) - 1
                    >= MAX_PROPERTIES
                ):

                    break

        except Exception as exc:

            record_error(product, "properties", exc)

    unit_rows = [[
        "STEP ID",
        "Class",
        "Unit type",
        "Prefix",
        "Name",
        "STEP record",
    ]]

    seen_units = set()

    for assignment in model.by_type(
        "IfcUnitAssignment"
    ):

        for unit in assignment.Units:

            if unit.id() in seen_units:
                continue

            seen_units.add(unit.id())

            unit_rows.append([
                _reference(unit),
                unit.is_a(),
                _cell(
                    getattr(unit, "UnitType", None),
                    limits,
                ),
                _cell(
                    getattr(unit, "Prefix", None),
                    limits,
                ),
                _cell(
                    getattr(unit, "Name", None),
                    limits,
                ),
                _cell(str(unit), limits),
            ])

    sections = [
        f"IFC schema: {model.schema}",
        f"Total entities: {sum(counts.values())}",
        f"Unique entity types: {len(counts)}",
        f"Projects and products: {len(objects)}",
        _preview("Entity counts", count_rows, 30),
        _preview("Project units", unit_rows, 12),
        _preview("Properties and quantities", property_rows),
        _preview("Objects", object_rows, 12),
        _preview("Relationships", relationship_rows, 8),
        "\n=== Original IFC source ===\n",
        source,
    ]

    notes = [
        "IFC entities and stored properties extracted.",
        "Coordinates and dimensions remain in source units.",
        "Type and material fields identify related objects.",
        "Geometry parameters are stored values; "
        "no 3D mesh reconstruction was performed.",
        "Structured table previews may omit rows present "
        "in Doc.tables.",
    ]

    if limits:

        notes.append(
            "Extraction limits reached: "
            + ", ".join(sorted(limits))
            + "."
        )

    if errors:

        notes.append(
            "Some object attributes could not be extracted: "
            + "; ".join(errors)
        )

    return Doc(
        name,
        "ifc",
        "\n".join(sections),
        tables=[
            count_rows,
            object_rows,
            property_rows,
            unit_rows,
            relationship_rows,
            entity_rows,
        ],
        note=" ".join(notes),
    )