import json

import ifcopenshell
import ifcopenshell.guid

from ple_core import readers
from ple_core.readers import ifc_reader


def make_ifc():

    model = ifcopenshell.file(schema="IFC4")

    def guid():
        return ifcopenshell.guid.new()

    unit = model.create_entity(
        "IfcSIUnit",
        UnitType="LENGTHUNIT",
        Prefix="MILLI",
        Name="METRE",
    )

    assignment = model.create_entity(
        "IfcUnitAssignment",
        Units=[unit],
    )

    project = model.create_entity(
        "IfcProject",
        GlobalId=guid(),
        Name="Engineering Project",
        UnitsInContext=assignment,
    )

    building = model.create_entity(
        "IfcBuilding",
        GlobalId=guid(),
        Name="Building A",
    )

    storey = model.create_entity(
        "IfcBuildingStorey",
        GlobalId=guid(),
        Name="Ground Floor",
    )

    point = model.create_entity(
        "IfcCartesianPoint",
        Coordinates=(100.0, 200.0, 300.0),
    )

    axis = model.create_entity(
        "IfcAxis2Placement3D",
        Location=point,
    )

    placement = model.create_entity(
        "IfcLocalPlacement",
        RelativePlacement=axis,
    )

    wall = model.create_entity(
        "IfcWall",
        GlobalId=guid(),
        Name="Wall S01",
        ObjectPlacement=placement,
    )

    model.create_entity(
        "IfcRelAggregates",
        GlobalId=guid(),
        RelatingObject=project,
        RelatedObjects=[building],
    )

    model.create_entity(
        "IfcRelAggregates",
        GlobalId=guid(),
        RelatingObject=building,
        RelatedObjects=[storey],
    )

    model.create_entity(
        "IfcRelContainedInSpatialStructure",
        GlobalId=guid(),
        RelatedElements=[wall],
        RelatingStructure=storey,
    )

    thickness = model.create_entity(
        "IfcPropertySingleValue",
        Name="ThicknessMm",
        NominalValue=model.create_entity(
            "IfcReal",
            203.2,
        ),
    )

    voltage = model.create_entity(
        "IfcPropertyBoundedValue",
        Name="RatedVoltage",
        SetPointValue=model.create_entity(
            "IfcElectricVoltageMeasure",
            480.0,
        ),
    )

    pset = model.create_entity(
        "IfcPropertySet",
        GlobalId=guid(),
        Name="EngineeringProperties",
        HasProperties=[thickness, voltage],
    )

    model.create_entity(
        "IfcRelDefinesByProperties",
        GlobalId=guid(),
        RelatedObjects=[wall],
        RelatingPropertyDefinition=pset,
    )

    return model.to_string().encode("utf-8")


def parse():
    return readers.parse_bytes("model.ifc", make_ifc())


def test_ifc_dispatch():

    doc = parse()

    assert doc.kind == "ifc"
    assert "IFC4" in doc.text


def test_ifc_entity_counts():

    doc = parse()

    counts = dict(doc.tables[0][1:])

    assert counts["IfcWall"] == "1"
    assert counts["IfcPropertySet"] == "1"


def test_ifc_product_metadata():

    doc = parse()

    walls = [
        row for row in doc.tables[1][1:]
        if row[1] == "IfcWall"
    ]

    assert len(walls) == 1
    assert walls[0][2] == "Wall S01"
    assert walls[0][5] == "Ground Floor"


def test_ifc_spatial_hierarchy():

    doc = parse()

    storeys = [
        row for row in doc.tables[1][1:]
        if row[1] == "IfcBuildingStorey"
    ]

    assert storeys[0][5] == "Building A"


def test_ifc_placement():

    doc = parse()

    wall = next(
        row for row in doc.tables[1][1:]
        if row[1] == "IfcWall"
    )

    assert json.loads(wall[8]) == [
        100.0, 200.0, 300.0
    ]


def test_ifc_property_values():

    doc = parse()

    thickness = next(
        row for row in doc.tables[2][1:]
        if row[4] == "ThicknessMm"
    )

    assert thickness[5] == "203.2"


def test_ifc_complex_property():

    doc = parse()

    voltage = next(
        row for row in doc.tables[2][1:]
        if row[4] == "RatedVoltage"
    )

    value = json.loads(voltage[5])

    assert value["SetPointValue"]["value"] == 480.0


def test_ifc_units():

    doc = parse()

    assert any(
        "MILLI" in row
        for row in doc.tables[3][1:]
    )


def test_ifc_relationships():

    doc = parse()

    assert any(
        row[1] == "IfcRelContainedInSpatialStructure"
        for row in doc.tables[4][1:]
    )


def test_ifc_source_preserved():

    data = make_ifc()

    doc = readers.parse_bytes("model.ifc", data)

    assert data.decode("utf-8") in doc.text


def test_ifc_malformed_preserves_text():

    data = b"Invalid IFC content"

    doc = readers.parse_bytes("broken.ifc", data)

    assert doc.kind == "text"
    assert "Invalid IFC content" in doc.text
    assert "IFC parsing failed" in doc.note


def test_ifc_object_limit(monkeypatch):

    monkeypatch.setattr(
        ifc_reader,
        "MAX_OBJECTS",
        1,
    )

    doc = parse()

    assert len(doc.tables[1]) == 2
    assert "limits" in doc.note

from ple_core import writers


def test_ifc_writer_updates_existing_project():

    initial = writers.to_ifc(
        json.dumps({
            "project_name": "Bridge Phase 1"
        })
    )

    before = ifcopenshell.file.from_string(
        initial.decode("utf-8")
    )

    updated = writers.to_ifc(
        json.dumps({
            "project_name": "Bridge Phase 2"
        }),
        existing_bytes=initial,
    )

    after = ifcopenshell.file.from_string(
        updated.decode("utf-8")
    )

    projects = after.by_type("IfcProject")

    assert len(projects) == 1
    assert projects[0].Name == "Bridge Phase 2"

    assert (
        projects[0].GlobalId
        == before.by_type("IfcProject")[0].GlobalId
    )


def test_ifc_writer_preserves_unspecified_name():

    initial = writers.to_ifc(
        json.dumps({
            "project_name": "Original Project"
        })
    )

    updated = writers.to_ifc(
        json.dumps({
            "elements": []
        }),
        existing_bytes=initial,
    )

    model = ifcopenshell.file.from_string(
        updated.decode("utf-8")
    )

    assert (
        model.by_type("IfcProject")[0].Name
        == "Original Project"
    )