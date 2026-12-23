
"""Tests for the P7 IFC query tool."""

import asyncio

import pytest

from ple_core.tools.ifc_query import ifc_query


SAMPLE_IFC = b"""ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');
FILE_NAME('sample.ifc','2026-12-23',('PLE'),('PLE'),'PLE','PLE','');
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPROJECT('project-guid',$,'Sample Project',$,$,$,$,$,$);
#2=IFCWALL('wall-guid',$,'External Wall','Main wall',$,$,$,$,$);
#3=IFCWALL('wall-guid-2',$,'Internal Wall','Partition wall',$,$,$,$,$);
#4=IFCDOOR('door-guid',$,'Main Door',$,$,$,$,$,$);
#5=IFCBUILDINGSTOREY('storey-guid',$,'Ground Floor',$,$,$,$,$,$);
ENDSEC;
END-ISO-10303-21;
"""


class FakeBridge:
    """A simple bridge that returns a sample IFC file."""

    async def read_file(self, path):
        assert path == "sample.ifc"
        return SAMPLE_IFC


def test_ifc_summary():
    result = asyncio.run(
        ifc_query(FakeBridge(), "sample.ifc", action="summary")
    )

    assert "Total entities: 5" in result
    assert "IFCWALL: 2" in result
    assert "IFCDOOR: 1" in result


def test_ifc_count_by_type():
    result = asyncio.run(
        ifc_query(
            FakeBridge(),
            "sample.ifc",
            action="count",
            ifc_type="IfcWall",
        )
    )

    assert result == "Matching entities: 2"


def test_ifc_list_by_type():
    result = asyncio.run(
        ifc_query(
            FakeBridge(),
            "sample.ifc",
            action="list",
            ifc_type="IfcDoor",
        )
    )

    assert "#4 | IFCDOOR | Name: Main Door" in result


def test_ifc_search_by_name():
    result = asyncio.run(
        ifc_query(
            FakeBridge(),
            "sample.ifc",
            action="search",
            name="external",
        )
    )

    assert "External Wall" in result
    assert "Internal Wall" not in result


def test_ifc_get_entity():
    result = asyncio.run(
        ifc_query(
            FakeBridge(),
            "sample.ifc",
            action="get",
            entity_id=4,
        )
    )

    assert "Entity ID: #4" in result
    assert "IFCDOOR" in result
    assert "Main Door" in result


def test_ifc_get_missing_entity():
    result = asyncio.run(
        ifc_query(
            FakeBridge(),
            "sample.ifc",
            action="get",
            entity_id=99,
        )
    )

    assert "was not found" in result


def test_ifc_invalid_action():
    with pytest.raises(ValueError, match="action must be"):
        asyncio.run(
            ifc_query(FakeBridge(), "sample.ifc", action="invalid")
        )


def test_ifc_empty_path():
    with pytest.raises(ValueError, match="path cannot be empty"):
        asyncio.run(
            ifc_query(FakeBridge(), "", action="summary")
        )


def test_ifc_search_without_filter():
    with pytest.raises(ValueError, match="requires a name or ifc_type"):
        asyncio.run(
            ifc_query(FakeBridge(), "sample.ifc", action="search")
        )


def test_ifc_invalid_file():
    class InvalidBridge:
        async def read_file(self, path):
            return b"This is not an IFC file"

    with pytest.raises(ValueError, match="valid IFC STEP file"):
        asyncio.run(
            ifc_query(InvalidBridge(), "invalid.ifc")
        )
