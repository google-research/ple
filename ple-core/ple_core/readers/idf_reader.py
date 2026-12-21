"""EnergyPlus IDF document reader."""

from __future__ import annotations

import re

from collections import Counter

from ple_core.types import Doc
from ple_core.readers.text_reader import decode_text


# Recognize quoted values before comments and delimiters.
_TOKEN = re.compile(
    r'"(?:[^"]|"")*"'
    r'|![^\r\n]*'
    r'|[,;]'
    r'|\r\n|[\r\n]'
    r'|[^",;!\r\n]+'
    r'|"'
)


def parse_idf(name: str, data: bytes) -> Doc:
    """Preserve IDF source and extract structured objects."""

    text, encoding = decode_text(data)

    objects = []
    current_object = []
    buffer = []
    issues = []

    last_field = None

    for match in _TOKEN.finditer(text):

        token = match.group()

        # Reset inline-comment association at line breaks.
        if token in ("\n", "\r", "\r\n"):

            buffer.append(token)
            last_field = None
            continue

        # Preserve inline comments as field descriptions.
        if token.startswith("!"):

            if last_field is not None:

                comment = token[1:].strip()

                if comment.startswith("-"):
                    comment = comment[1:].strip()

                last_field[1] = comment

            continue

        # Unmatched quote: retain source but do not guess
        # the remaining object's boundaries.
        if token == '"':

            issues.append(
                "Incomplete quoted value"
            )
            break

        # A comma ends a field. A semicolon ends an object.
        if token in (",", ";"):

            value = "".join(buffer).strip()

            field = [value, ""]

            current_object.append(field)

            buffer.clear()

            last_field = field

            if token == ";":

                if current_object[0][0]:

                    objects.append(
                        current_object
                    )

                else:
                    issues.append(
                        "Empty object type"
                    )

                current_object = []

            continue

        # Ordinary text or a complete quoted value.
        buffer.append(token)

        if token.strip():
            last_field = None

    if current_object or "".join(buffer).strip():

        issues.append(
            "Incomplete object at end of file"
        )

    # A single structured table containing every object
    # and every field in original order.
    table = [[
        "Object number",
        "Object type",
        "Field number",
        "Value",
        "Inline comment"
    ]]

    object_counts = Counter()

    total_fields = 0

    for object_number, obj in enumerate(
        objects,
        start=1
    ):

        object_type = obj[0][0]

        object_counts[object_type] += 1

        for field_number, field in enumerate(obj):

            value, comment = field

            table.append([
                str(object_number),
                object_type,
                str(field_number),
                value,
                comment
            ])

            if field_number > 0:
                total_fields += 1

    notes = [
        f"Encoding: {encoding}.",
        f"Complete objects: {len(objects)}.",
        f"Unique object types: {len(object_counts)}.",
        f"Fields: {total_fields}.",
        "Original source and comments preserved."
    ]

    if issues:

        notes.append(
            "Parsing issues: "
            + "; ".join(issues[:10])
            + "."
        )

    notes.append(
        "Field descriptions are extracted from inline "
        "comments and are not verified against an "
        "EnergyPlus data dictionary."
    )

    if not objects:

        notes.append(
            "No complete objects extracted."
        )

    return Doc(
        name,
        "idf",
        text,
        tables=[table] if objects else [],
        note=" ".join(notes)
    )