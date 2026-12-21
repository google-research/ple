"""PLY point cloud and mesh document reader."""

from __future__ import annotations

import io
import numpy as np

from ple_core.types import Doc


MAX_HEADER_BYTES = 65_536
MAX_RECORDS = 2_000_000
MAX_TABLE_CELLS = 2_000_000
MAX_LIST_LENGTH = 100_000


TYPES = {
    "char": "i1",
    "int8": "i1",
    "uchar": "u1",
    "uint8": "u1",
    "short": "i2",
    "int16": "i2",
    "ushort": "u2",
    "uint16": "u2",
    "int": "i4",
    "int32": "i4",
    "uint": "u4",
    "uint32": "u4",
    "float": "f4",
    "float32": "f4",
    "double": "f8",
    "float64": "f8"
}


def _header(stream):

    lines = []
    elements = []
    fmt = None

    first = stream.readline().strip()

    if first != b"ply":
        raise ValueError("Invalid PLY signature")

    lines.append("ply")

    while True:

        raw = stream.readline(MAX_HEADER_BYTES + 1)

        if not raw:
            raise ValueError("Missing end_header")

        if stream.tell() > MAX_HEADER_BYTES:
            raise ValueError("PLY header too large")

        line = raw.decode("ascii").strip()

        lines.append(line)

        if line == "end_header":
            break

        tokens = line.split()

        if not tokens:
            continue

        keyword = tokens[0]

        if keyword == "format":

            if len(tokens) != 3 or tokens[2] != "1.0":
                raise ValueError("Unsupported PLY version")

            fmt = tokens[1]

        elif keyword == "element":

            if len(tokens) != 3:
                raise ValueError("Invalid element")

            count = int(tokens[2])

            if count < 0:
                raise ValueError("Negative element count")

            if any(
                e["name"] == tokens[1]
                for e in elements
            ):
                raise ValueError("Duplicate element name")

            elements.append({
                "name": tokens[1],
                "count": count,
                "properties": []
            })

        elif keyword == "property":

            if not elements:
                raise ValueError(
                    "Property declared before element"
                )

            if len(tokens) == 3:

                prop = (
                    tokens[2],
                    TYPES[tokens[1]],
                    None
                )

            elif (
                len(tokens) == 5
                and tokens[1] == "list"
            ):

                count_type = TYPES[tokens[2]]

                if np.dtype(count_type).kind not in "iu":
                    raise ValueError(
                        "Invalid list count type"
                    )

                prop = (
                    tokens[4],
                    TYPES[tokens[3]],
                    count_type
                )

            else:
                raise ValueError("Invalid property")

            if any(
                p[0] == prop[0]
                for p in elements[-1]["properties"]
            ):
                raise ValueError("Duplicate property name")

            elements[-1]["properties"].append(prop)

        elif keyword not in ("comment", "obj_info"):

            raise ValueError(
                f"Unsupported header declaration: {keyword}"
            )

    if fmt not in (
        "ascii",
        "binary_little_endian",
        "binary_big_endian"
    ):
        raise ValueError("Unsupported PLY format")

    if sum(
        e["count"] for e in elements
    ) > MAX_RECORDS:

        raise ValueError("PLY record limit exceeded")

    for element in elements:

        if not element["properties"]:
            raise ValueError("Element has no properties")

    return fmt, elements, lines


def _ascii_value(token, code):

    dtype = np.dtype(code)

    if dtype.kind in "iu":

        value = int(token)
        bounds = np.iinfo(dtype)

        if not bounds.min <= value <= bounds.max:
            raise ValueError("Integer outside PLY type range")

        return dtype.type(value)

    return dtype.type(float(token))


def _ascii_record(stream, properties):

    while True:

        line = stream.readline()

        if not line:
            raise ValueError("Incomplete ASCII payload")

        tokens = line.split()

        if tokens:
            break

    offset = 0
    row = []

    for name, dtype, count_type in properties:

        if offset >= len(tokens):
            raise ValueError("Missing ASCII field")

        if count_type is None:

            row.append(
                _ascii_value(tokens[offset], dtype)
            )

            offset += 1

        else:

            count = int(
                _ascii_value(
                    tokens[offset],
                    count_type
                )
            )

            offset += 1

            if not 0 <= count <= MAX_LIST_LENGTH:
                raise ValueError("Invalid list length")

            if offset + count > len(tokens):
                raise ValueError("Incomplete ASCII list")

            row.append([
                _ascii_value(token, dtype)
                for token in tokens[offset:offset + count]
            ])

            offset += count

    if offset != len(tokens):
        raise ValueError("Unexpected ASCII fields")

    return row


def _binary_values(stream, dtype, count):

    size = dtype.itemsize * count

    raw = stream.read(size)

    if len(raw) != size:
        raise ValueError("Incomplete binary payload")

    return np.frombuffer(
        raw,
        dtype=dtype,
        count=count
    )


def _binary_record(stream, properties, endian):

    row = []

    for name, value_type, count_type in properties:

        dtype = np.dtype(endian + value_type)

        if count_type is None:

            value = _binary_values(
                stream, dtype, 1
            )[0]

            row.append(value)

        else:

            count = int(
                _binary_values(
                    stream,
                    np.dtype(endian + count_type),
                    1
                )[0]
            )

            if not 0 <= count <= MAX_LIST_LENGTH:
                raise ValueError("Invalid list length")

            row.append(
                _binary_values(
                    stream,
                    dtype,
                    count
                )
            )

    return row


def _cell(value):

    if isinstance(value, (list, np.ndarray)):

        return (
            "["
            + ", ".join(str(v) for v in value)
            + "]"
        )

    return str(value)


def _vertex_summary(array, names):

    lines = []

    if all(axis in names for axis in ("x", "y", "z")):

        if len(array):

            xyz = np.column_stack([
                array["x"],
                array["y"],
                array["z"]
            ])

            valid = np.isfinite(xyz).all(axis=1)

            lines.append(
                f"Invalid XYZ vertices: "
                f"{len(array) - int(valid.sum())}"
            )

            if valid.any():

                values = xyz[valid]

                minimum = values.min(axis=0)
                maximum = values.max(axis=0)

                for i, axis in enumerate("XYZ"):

                    lines.append(
                        f"{axis} range: "
                        f"{float(minimum[i])} to "
                        f"{float(maximum[i])}"
                    )

    if "intensity" in names and len(array):

        intensity = array["intensity"]

        finite = intensity[
            np.isfinite(intensity)
        ]

        if len(finite):

            lines.append(
                f"Intensity range: "
                f"{float(finite.min())} to "
                f"{float(finite.max())}"
            )

    return lines


def parse_ply(name: str, data: bytes) -> Doc:

    stream = io.BytesIO(data)

    fmt, elements, header = _header(stream)

    endian = (
        "<" if fmt == "binary_little_endian"
        else ">" if fmt == "binary_big_endian"
        else "="
    )

    parts = [
        f"Format: {fmt}",
        "=== Original PLY header ===",
        *header,
        "=== Geometry summary ==="
    ]

    tables = []
    remaining_cells = MAX_TABLE_CELLS
    sampled = []

    for element in elements:

        element_name = element["name"]
        count = element["count"]
        properties = element["properties"]

        names = [p[0] for p in properties]

        parts.append(f"{element_name}: {count}")

        parts.append(
            "Properties: " + ", ".join(names)
        )

        width = len(names) + 1

        if count * width <= remaining_cells:
            limit = count
        else:
            limit = min(
                count,
                100,
                remaining_cells // width
            )

        remaining_cells -= limit * width

        table = [["Index"] + names]

        scalar_only = all(
            p[2] is None for p in properties
        )

        if scalar_only:

            dtype = np.dtype([
                (prop_name, endian + value_type)
                for prop_name, value_type, _ in properties
            ])

            if fmt == "ascii":

                array = np.empty(
                    count,
                    dtype=dtype
                )

                for i in range(count):

                    array[i] = tuple(
                        _ascii_record(stream, properties)
                    )

            else:

                array = _binary_values(
                    stream,
                    dtype,
                    count
                )

            if element_name == "vertex":

                parts.extend(
                    _vertex_summary(array, names)
                )

            for i, record in enumerate(array[:limit]):

                table.append(
                    [str(i)]
                    + [
                        _cell(record[prop_name])
                        for prop_name in names
                    ]
                )

        else:

            # Variable-length list properties,
            # including mesh face vertex indices.
            for i in range(count):

                if fmt == "ascii":

                    record = _ascii_record(
                        stream,
                        properties
                    )

                else:

                    record = _binary_record(
                        stream,
                        properties,
                        endian
                    )

                if i < limit:

                    table.append(
                        [str(i)]
                        + [_cell(v) for v in record]
                    )

        if limit < count:

            sampled.append(
                f"{element_name}: {limit}/{count} rows"
            )

        tables.append(table)

        parts.append(
            f"=== {element_name} preview "
            f"({min(limit, 5)} rows) ==="
        )

        for row in table[:6]:

            parts.append(
                " | ".join(row)
            )

    trailing = stream.read()

    if trailing.strip(b" \r\n\t"):

        raise ValueError(
            "Unexpected trailing PLY payload"
        )

    note = (
        "PLY element data extracted. "
        "Coordinates remain in the source coordinate frame. "
        "Vertex indices are zero-based. "
        "Geometry statistics use finite scalar XYZ vertices."
    )

    if sampled:

        note += (
            " Table sampling applied: "
            + "; ".join(sampled)
            + "."
        )

    else:

        note += " All declared element rows preserved."

    return Doc(
        name,
        "ply",
        "\n".join(parts),
        tables=tables,
        note=note
    )