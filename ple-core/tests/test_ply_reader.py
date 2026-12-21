import struct

import pytest

from ple_core import readers


def make_ply(fmt, payload, count=2):

    header = (
        "ply\n"
        f"format {fmt} 1.0\n"
        "comment units: feet\n"
        f"element vertex {count}\n"
        "property float x\n"
        "property float y\n"
        "property float z\n"
        "end_header\n"
    )

    return header.encode("ascii") + payload


def test_ply_ascii():

    data = make_ply(
        "ascii",
        b"1 2 3\n4 5 6\n"
    )

    doc = readers.parse_bytes("scan.ply", data)

    assert doc.kind == "ply"
    assert "vertex: 2" in doc.text
    assert len(doc.tables[0]) == 3


@pytest.mark.parametrize(
    "fmt, endian",
    [
        ("binary_little_endian", "<"),
        ("binary_big_endian", ">")
    ]
)
def test_ply_binary(fmt, endian):

    payload = struct.pack(
        endian + "6f",
        1, 2, 3, 4, 5, 6
    )

    doc = readers.parse_bytes(
        "scan.ply",
        make_ply(fmt, payload)
    )

    assert doc.kind == "ply"

    assert [
        float(x) for x in doc.tables[0][1][1:]
    ] == [1, 2, 3]

    assert [
        float(x) for x in doc.tables[0][2][1:]
    ] == [4, 5, 6]


def test_ply_bounding_box():

    doc = readers.parse_bytes(
        "scan.ply",
        make_ply(
            "ascii",
            b"1 2 3\n4 5 6\n"
        )
    )

    assert "X range: 1.0 to 4.0" in doc.text
    assert "Y range: 2.0 to 5.0" in doc.text
    assert "Z range: 3.0 to 6.0" in doc.text


def test_ply_metadata():

    doc = readers.parse_bytes(
        "scan.ply",
        make_ply("ascii", b"1 2 3\n4 5 6\n")
    )

    assert "units: feet" in doc.text


def test_ply_vertex_intensity():

    data = (
        b"ply\n"
        b"format ascii 1.0\n"
        b"element vertex 1\n"
        b"property float x\n"
        b"property float y\n"
        b"property float z\n"
        b"property float intensity\n"
        b"end_header\n"
        b"1 2 3 128\n"
    )

    doc = readers.parse_bytes("intensity.ply", data)

    assert "intensity" in doc.tables[0][0]

    assert float(
        doc.tables[0][1][-1]
    ) == 128


@pytest.mark.parametrize("binary", [False, True])
def test_ply_face_lists(binary):

    fmt = (
        "binary_little_endian"
        if binary else "ascii"
    )

    header = (
        "ply\n"
        f"format {fmt} 1.0\n"
        "element vertex 3\n"
        "property float x\n"
        "property float y\n"
        "property float z\n"
        "element face 1\n"
        "property list uchar int vertex_indices\n"
        "end_header\n"
    ).encode("ascii")

    if binary:

        payload = (
            struct.pack(
                "<9f",
                0, 0, 0,
                1, 0, 0,
                0, 1, 0
            )
            + struct.pack("<B3i", 3, 0, 1, 2)
        )

    else:

        payload = (
            b"0 0 0\n"
            b"1 0 0\n"
            b"0 1 0\n"
            b"3 0 1 2\n"
        )

    doc = readers.parse_bytes(
        "mesh.ply",
        header + payload
    )

    assert doc.kind == "ply"
    assert len(doc.tables) == 2
    assert "face: 1" in doc.text
    assert doc.tables[1][1][1] == "[0, 1, 2]"


def test_ply_truncated_binary():

    doc = readers.parse_bytes(
        "broken.ply",
        make_ply(
            "binary_little_endian",
            b"\x00\x00"
        )
    )

    assert doc.kind == "binary"


def test_ply_invalid_signature():

    doc = readers.parse_bytes(
        "invalid.ply",
        b"Not a PLY file"
    )

    assert doc.kind == "binary"


def test_ply_invalid_ascii_row():

    doc = readers.parse_bytes(
        "broken.ply",
        make_ply("ascii", b"1 2\n4 5 6\n")
    )

    assert doc.kind == "binary"


def test_ply_nonfinite_coordinates():

    doc = readers.parse_bytes(
        "scan.ply",
        make_ply(
            "ascii",
            b"NaN 2 3\n4 5 6\n"
        )
    )

    assert doc.kind == "ply"
    assert "Invalid XYZ vertices: 1" in doc.text
    assert "X range: 4.0 to 4.0" in doc.text


def test_ply_empty_cloud():

    doc = readers.parse_bytes(
        "empty.ply",
        make_ply("ascii", b"", count=0)
    )

    assert doc.kind == "ply"
    assert "vertex: 0" in doc.text