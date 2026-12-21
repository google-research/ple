"""FreeCAD FCStd metadata and CAD property reader."""

from __future__ import annotations

import io
import zipfile
import xml.etree.ElementTree as ET

from ple_core.types import Doc


MAX_XML_BYTES = 16 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 2048


class _SafeTreeBuilder(ET.TreeBuilder):
    """Reject DTD declarations in archive XML."""

    def doctype(self, name, pubid, system):
        raise ValueError(
            "XML DOCTYPE is not supported"
        )


def _read_xml(archive, item):

    if item.file_size > MAX_XML_BYTES:

        raise ValueError(
            "XML exceeds safe extraction limit"
        )

    with archive.open(item) as stream:

        data = stream.read(MAX_XML_BYTES + 1)

    if len(data) > MAX_XML_BYTES:

        raise ValueError(
            "XML exceeds safe extraction limit"
        )

    parser = ET.XMLParser(
        target=_SafeTreeBuilder()
    )

    return ET.fromstring(
        data,
        parser=parser
    )


def _property_value(prop):
    """Preserve simple values and complex XML structures."""

    children = list(prop)

    if len(children) == 1:

        child = children[0]

        if (
            not list(child)
            and set(child.attrib) == {"value"}
            and not (child.text or "").strip()
        ):

            return child.get("value", "")

    if not children:

        return (prop.text or "").strip()

    # Placements, links, property lists, expressions,
    # shape references and other complex values.
    return " ".join(
        ET.tostring(
            child,
            encoding="unicode"
        ).strip()
        for child in children
    )


def _property_row(object_name, object_type, prop):

    return [
        object_name,
        object_type,
        prop.get("name", ""),
        prop.get("type", ""),
        _property_value(prop),
        prop.get("group", ""),
        prop.get("doc", ""),
        ET.tostring(
            prop,
            encoding="unicode"
        ).strip()
    ]


def _property_text(row):

    name = row[2]
    value = row[4]
    description = row[6]

    result = f"{name}: {value}"

    if description:

        result += f" ({description})"

    return result


def parse_fcstd(name: str, data: bytes) -> Doc:
    """Read FreeCAD objects and metadata without executing CAD."""

    parts = []
    notes = []

    with zipfile.ZipFile(io.BytesIO(data)) as archive:

        members = archive.infolist()

        if len(members) > MAX_ARCHIVE_MEMBERS:

            raise ValueError(
                "Archive member count exceeds limit"
            )

        documents = [
            item for item in members
            if item.filename.lower() == "document.xml"
        ]

        if len(documents) != 1:

            raise ValueError(
                "Expected exactly one Document.xml"
            )

        root = _read_xml(
            archive,
            documents[0]
        )

        if root.tag != "Document":

            raise ValueError(
                "Invalid FreeCAD document root"
            )

        parts.append(
            "=== FreeCAD document metadata ==="
        )

        for key, value in root.attrib.items():

            parts.append(f"{key}: {value}")

        # Preserve archive inventory without extracting
        # members to the filesystem.
        parts.append(
            "\n=== Embedded archive resources ==="
        )

        geometry_count = 0

        for item in members:

            if item.is_dir():
                continue

            parts.append(
                f"{item.filename} | "
                f"{item.file_size} bytes"
            )

            if item.filename.lower().endswith(
                (".brp", ".brep")
            ):

                geometry_count += 1

        # Object declarations.
        declared_objects = root.findall(
            "./Objects/Object"
        )

        declarations = [[
            "Name", "Type", "ID"
        ]]

        object_types = {}

        for obj in declared_objects:

            object_name = obj.get("name", "")
            object_type = obj.get("type", "")
            object_id = obj.get("id", "")

            declarations.append([
                object_name,
                object_type,
                object_id
            ])

            object_types[object_name] = object_type

        parts.append(
            "\n=== CAD object declarations ==="
        )

        parts.append(
            f"Objects: {len(declared_objects)}"
        )

        for row in declarations[1:]:

            parts.append(" | ".join(row))

        property_header = [
            "Object",
            "Object type",
            "Property",
            "Property type",
            "Value",
            "Group",
            "Description",
            "Property XML"
        ]

        # Document-level properties.
        document_properties = [
            property_header.copy()
        ]

        parts.append(
            "\n=== Document properties ==="
        )

        for prop in root.findall(
            "./Properties/Property"
        ):

            row = _property_row(
                "Document",
                "",
                prop
            )

            document_properties.append(row)

            parts.append(
                _property_text(row)
            )

        # Object-level engineering properties.
        object_properties = [
            property_header.copy()
        ]

        object_data = root.findall(
            "./ObjectData/Object"
        )

        for obj in object_data:

            object_name = obj.get("name", "")

            object_type = object_types.get(
                object_name,
                "Unknown"
            )

            parts.append(
                f"\n=== Object: {object_name} "
                f"({object_type}) ==="
            )

            for prop in obj.findall(
                "./Properties/Property"
            ):

                row = _property_row(
                    object_name,
                    object_type,
                    prop
                )

                object_properties.append(row)

                parts.append(
                    _property_text(row)
                )

        # Preserve other XML metadata, including
        # object dependencies and complex relationships.
        parts.append(
            "\n=== Document XML ==="
        )

        parts.append(
            ET.tostring(
                root,
                encoding="unicode"
            )
        )

        notes.extend([
            f"Objects declared: {len(declared_objects)}.",

            f"Object properties: "
            f"{len(object_properties) - 1}.",

            f"Document properties: "
            f"{len(document_properties) - 1}.",

            f"Geometry resources: {geometry_count}.",

            "Stored CAD properties and XML metadata extracted.",

            "BREP geometry and GUI data are listed but "
            "not evaluated. No CAD recomputation performed."
        ])

        return Doc(
            name,
            "fcstd",
            "\n".join(parts),
            tables=[
                declarations,
                object_properties,
                document_properties
            ],
            note=" ".join(notes)
        )