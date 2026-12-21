"""Structured CSV (.csv) and BIM IFC (.ifc) deliverable generators (owner: P9)."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from ple_core.writers.markdown import parse_markdown, plain_text


def to_csv(md: str) -> bytes:
  """Extracts Markdown tables into clean CSV; falls back to raw UTF-8 text."""
  table_rows: list[list[str]] = []
  for kind, val in parse_markdown(md):
    if kind == "table":
      table_rows.extend(val)
  if not table_rows:
    return (md if md.strip() else "Deliverable\n").encode("utf-8")
  buf = io.StringIO()
  writer = csv.writer(buf, lineterminator="\n")
  for row in table_rows:
    writer.writerow([plain_text(c) for c in row])
  return buf.getvalue().encode("utf-8")


def _extract_json_spec(md: str) -> dict[str, Any]:
  """Extracts a JSON object from fenced code blocks or raw text."""
  for kind, val in parse_markdown(md):
    if kind == "code":
      try:
        parsed = json.loads(val)
        if isinstance(parsed, dict):
          return parsed
      except Exception:
        continue
  try:
    parsed = json.loads(md)
    if isinstance(parsed, dict):
      return parsed
  except Exception:
    pass
  return {}


def to_ifc(md: str, existing_bytes: bytes | None = None) -> bytes:
  """Creates or updates an IFC4 BIM model from a JSON specification in Markdown."""
  spec = _extract_json_spec(md)
  project_name = str(spec.get("project_name") or "Engineering Deliverable")
  site_name = str(spec.get("site_name") or "Default Site")
  building_name = str(spec.get("building_name") or "Main Building")
  storey_name = str(spec.get("storey_name") or "Level 1")
  elements = spec.get("elements") if isinstance(spec.get("elements"), list) else []

  try:
    import ifcopenshell  # type: ignore[import-not-found]
    import ifcopenshell.api  # type: ignore[import-not-found]

    if existing_bytes:
      model = ifcopenshell.file.from_string(existing_bytes.decode("utf-8", errors="replace"))
      if spec.get("project_name"):

        projects = model.by_type("IfcProject")

        if projects:
            projects[0].Name = project_name
      storeys = model.by_type("IfcBuildingStorey")
      storey = storeys[0] if storeys else ifcopenshell.api.run(
          "root.create_entity", model, ifc_class="IfcBuildingStorey", name=storey_name
      )
    else:
      model = ifcopenshell.api.run("project.create_file", version="IFC4")
      project = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcProject", name=project_name)
      ifcopenshell.api.run("unit.assign_unit", model)
      site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name=site_name)
      building = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuilding", name=building_name)
      storey = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuildingStorey", name=storey_name)

      ifcopenshell.api.run("aggregate.assign_object", model, relating_object=project, products=[site])
      ifcopenshell.api.run("aggregate.assign_object", model, relating_object=site, products=[building])
      ifcopenshell.api.run("aggregate.assign_object", model, relating_object=building, products=[storey])

    for idx, elem in enumerate(elements, start=1):
      if not isinstance(elem, dict):
        continue
      try:
        ifc_class = str(elem.get("ifc_class") or "IfcBuildingElementProxy")
        elem_name = str(elem.get("name") or f"Element-{idx}")
        existing_match = next((e for e in model.by_type(ifc_class) if getattr(e, "Name", None) == elem_name), None)
        if existing_match is not None:
          entity = existing_match
        else:
          entity = ifcopenshell.api.run("root.create_entity", model, ifc_class=ifc_class, name=elem_name)
          ifcopenshell.api.run("spatial.assign_container", model, relating_structure=storey, products=[entity])
        props = elem.get("properties")
        if isinstance(props, dict) and props:
          pset = ifcopenshell.api.run("pset.add_pset", model, product=entity, name="Pset_EngineeringDesign")
          ifcopenshell.api.run("pset.edit_pset", model, pset=pset, properties=props)
      except Exception:
        continue

    return model.to_string().encode("utf-8")
  except ImportError:
    if existing_bytes and b"ISO-10303-21;" in existing_bytes:
      text = existing_bytes.decode("utf-8", errors="replace")
      note = f"\n/* Updated deliverable: {project_name.replace('*/', '* /')} */"
      return text.replace("ISO-10303-21;", "ISO-10303-21;" + note, 1).encode("utf-8")
    safe_proj = project_name.replace("'", "''")
    step = (
        "ISO-10303-21;\n"
        "HEADER;\n"
        "FILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');\n"
        "FILE_NAME('deliverable.ifc','2026-12-16T00:00:00',('PLE'),('PLE'),'PLE-P9','PLE-P9','');\n"
        "FILE_SCHEMA(('IFC4'));\n"
        "ENDSEC;\n"
        "DATA;\n"
        f"#1=IFCPROJECT('0000000000000000000001',$,'{safe_proj}',$,$,$,$,$,$);\n"
        "ENDSEC;\n"
        "END-ISO-10303-21;\n"
    )
    return step.encode("utf-8")