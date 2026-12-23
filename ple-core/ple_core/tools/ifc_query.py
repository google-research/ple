
"""Query IFC (Industry Foundation Classes) STEP files (owner: P7)."""

from __future__ import annotations

import re
from typing import Any


MAX_RESULTS = 100


def _split_arguments(text: str) -> list[str]:
    """Split IFC arguments without splitting commas inside nested values."""
    parts = []
    current = []
    depth = 0
    quoted = False
    i = 0

    while i < len(text):
        char = text[i]

        if char == "'":
            current.append(char)

            if quoted and i + 1 < len(text) and text[i + 1] == "'":
                current.append("'")
                i += 2
                continue

            quoted = not quoted

        elif not quoted:
            if char == "(":
                depth += 1
                current.append(char)
            elif char == ")":
                depth -= 1
                current.append(char)
            elif char == "," and depth == 0:
                parts.append("".join(current).strip())
                current = []
            else:
                current.append(char)
        else:
            current.append(char)

        i += 1

    if current:
        parts.append("".join(current).strip())

    return parts


def _decode_value(value: str) -> str | None:
    """Convert a basic IFC STEP value into readable text."""
    value = value.strip()

    if value == "$" or value == "*":
        return None

    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")

    return value


def _parse_entities(data: bytes) -> list[dict[str, Any]]:
    """Extract basic entities from an IFC STEP file."""
    text = data.decode("utf-8", errors="replace")

    if "ISO-10303-21;" not in text or "DATA;" not in text:
        raise ValueError("File does not appear to be a valid IFC STEP file")

    # Match entity statements, including statements spanning multiple lines.
    pattern = re.compile(
        r"#(\d+)\s*=\s*([A-Z][A-Z0-9_]*)\s*\((.*?)\)\s*;",
        re.IGNORECASE | re.DOTALL,
    )

    entities = []

    for match in pattern.finditer(text):
        entity_id = int(match.group(1))
        ifc_type = match.group(2).upper()
        arguments = _split_arguments(match.group(3))

        entities.append({
            "id": entity_id,
            "ifc_type": ifc_type,
            "global_id": _decode_value(arguments[0]) if arguments else None,
            "name": _decode_value(arguments[2]) if len(arguments) > 2 else None,
            "description": _decode_value(arguments[3]) if len(arguments) > 3 else None,
            "arguments": arguments,
        })

    return entities


async def ifc_query(
    bridge: Any,
    path: str,
    action: str = "summary",
    ifc_type: str | None = None,
    name: str | None = None,
    entity_id: int | None = None,
    limit: int = 20,
) -> str:
    """Query an IFC file for its entities and basic attributes."""

    if not isinstance(path, str) or not path.strip():
        raise ValueError("IFC file path cannot be empty")

    if action not in {"summary", "count", "list", "search", "get"}:
        raise ValueError(
            "action must be summary, count, list, search, or get"
        )

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")

    limit = min(limit, MAX_RESULTS)

    if action == "get":
        if isinstance(entity_id, bool) or not isinstance(entity_id, int) or entity_id < 1:
            raise ValueError("get action requires a positive integer entity_id")

    data = await bridge.read_file(path)
    entities = _parse_entities(data)

    # Apply optional filters.
    filtered = entities

    if ifc_type:
        wanted_type = ifc_type.upper()
        filtered = [
            entity for entity in filtered
            if entity["ifc_type"] == wanted_type
        ]

    if name:
        wanted_name = name.casefold()
        filtered = [
            entity for entity in filtered
            if wanted_name in (entity["name"] or "").casefold()
        ]

    if action == "summary":
        counts: dict[str, int] = {}

        for entity in entities:
            kind = entity["ifc_type"]
            counts[kind] = counts.get(kind, 0) + 1

        lines = [
            f"IFC file: {path}",
            f"Total entities: {len(entities)}",
            "Entity counts:",
        ]

        for kind, count in sorted(counts.items()):
            lines.append(f"  {kind}: {count}")

        return "\n".join(lines)

    if action == "count":
        return f"Matching entities: {len(filtered)}"

    if action == "get":
        matches = [
            entity for entity in entities
            if entity["id"] == entity_id
        ]

        if not matches:
            return f"Entity #{entity_id} was not found."

        selected = matches[0]
        lines = [
            f"Entity ID: #{selected['id']}",
            f"IFC type: {selected['ifc_type']}",
            f"Global ID: {selected['global_id']}",
            f"Name: {selected['name']}",
            f"Description: {selected['description']}",
            f"Raw arguments: {selected['arguments']}",
        ]

        return "\n".join(lines)

    if action == "search" and not name and not ifc_type:
        raise ValueError("search requires a name or ifc_type filter")

    selected = filtered[:limit]

    if not selected:
        return "No matching IFC entities found."

    lines = [f"Matching entities: {len(filtered)}"]

    for entity in selected:
        lines.append(
            f"#{entity['id']} | {entity['ifc_type']} | "
            f"Name: {entity['name'] or 'Unnamed'} | "
            f"Global ID: {entity['global_id'] or 'N/A'}"
        )

    if len(filtered) > limit:
        lines.append(f"... and {len(filtered) - limit} more")

    return "\n".join(lines)
