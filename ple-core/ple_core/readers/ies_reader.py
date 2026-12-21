"""IES LM-63-2002 photometric file reader."""

from __future__ import annotations

import math
import re

from ple_core.types import Doc
from ple_core.readers.text_reader import decode_text


MAX_CANDELA_VALUES = 250_000

HEADER_FIELDS = (
    "Number of lamps",
    "Lumens per lamp",
    "Candela multiplier",
    "Vertical angles",
    "Horizontal angles",
    "Photometric type",
    "Units type",
    "Width",
    "Length",
    "Height",
    "Ballast factor",
    "Reserved value",
    "Input watts",
)


def _positive_count(value: str) -> int:

    number = float(value)

    if not number.is_integer() or number <= 0:
        raise ValueError(
            f"Invalid positive count: {value}"
        )

    return int(number)


def parse_ies(name: str, data: bytes) -> Doc:
    """Extract fixture metadata and raw candela measurements."""

    text, encoding = decode_text(data)

    lines = text.strip().splitlines()

    if not lines:
        raise ValueError("Empty IES file")

    version = lines[0].strip()

    if not version.upper().startswith("IESNA"):
        raise ValueError("Unrecognized IES format")

    notes = [
        f"Encoding: {encoding}."
    ]

    if version.upper() != "IESNA:LM-63-2002":
        return Doc(
            name,
            "ies",
            text,
            note=(
                "IES version not supported for structured "
                "parsing; raw source preserved."
            )
        )

    try:
        tilt_index = None
        tilt = None

        for index, line in enumerate(lines):

            match = re.fullmatch(
                r"\s*TILT\s*=\s*(.+?)\s*",
                line,
                flags=re.IGNORECASE
            )

            if match:
                tilt_index = index
                tilt = match.group(1)
                break

        if tilt_index is None:
            raise ValueError(
                "Missing TILT declaration"
            )

        # Preserve all original metadata and continuation lines.
        parts = lines[:tilt_index + 1]

        raw_numeric = "\n".join(
            lines[tilt_index + 1:]
        )

        tokens = re.split(
            r"[\s,]+",
            raw_numeric.strip()
        )

        tokens = [
            token for token in tokens
            if token
        ]

        # Reject invalid numeric values before using them.
        for token in tokens:
            value = float(token)

            if not math.isfinite(value):
                raise ValueError(
                    f"Non-finite numeric value: {token}"
                )

        offset = 0

        # Optional embedded tilt data.
        if tilt.upper() == "INCLUDE":

            if len(tokens) < 2:
                raise ValueError(
                    "Incomplete tilt header"
                )

            geometry = tokens[0]
            count = _positive_count(tokens[1])

            offset = 2 + 2 * count

            if len(tokens) < offset:
                raise ValueError(
                    "Incomplete tilt data"
                )

            tilt_angles = tokens[2:2 + count]

            tilt_factors = tokens[
                2 + count:offset
            ]

            parts.extend([
                f"Tilt geometry: {geometry}",
                "Tilt angles: "
                + ", ".join(tilt_angles),

                "Tilt factors: "
                + ", ".join(tilt_factors)
            ])

        elif tilt.upper() != "NONE":

            notes.append(
                f"External tilt file {tilt} not loaded."
            )

        values = tokens[offset:]

        if len(values) < 13:
            raise ValueError(
                "Incomplete photometric header"
            )

        header = values[:13]

        n_vertical = _positive_count(header[3])
        n_horizontal = _positive_count(header[4])

        expected_candela = (
            n_vertical * n_horizontal
        )

        if expected_candela > MAX_CANDELA_VALUES:
            raise ValueError(
                "Candela matrix exceeds structured "
                "reader limit"
            )

        expected_total = (
            13
            + n_vertical
            + n_horizontal
            + expected_candela
        )

        if len(values) < expected_total:
            raise ValueError(
                f"Incomplete numeric data: expected "
                f"{expected_total} values, "
                f"found {len(values)}"
            )

        if len(values) > expected_total:
            raise ValueError(
                "Unexpected trailing numeric values"
            )

        parts.append("\n=== Fixture parameters ===")

        for field, value in zip(
            HEADER_FIELDS,
            header
        ):
            parts.append(f"{field}: {value}")

        if header[6] == "1":
            parts.append("Dimension units: feet")

        elif header[6] == "2":
            parts.append("Dimension units: metres")

        vertical_start = 13
        horizontal_start = (
            vertical_start + n_vertical
        )
        candela_start = (
            horizontal_start + n_horizontal
        )

        vertical_angles = values[
            vertical_start:horizontal_start
        ]

        horizontal_angles = values[
            horizontal_start:candela_start
        ]

        candela_values = values[candela_start:]

        # Preserve original values rather than rounding
        # or applying photometric corrections.
        table = [
            ["Horizontal / Vertical (degrees)"]
            + vertical_angles
        ]

        for index, angle in enumerate(
            horizontal_angles
        ):

            start = index * n_vertical
            end = start + n_vertical

            table.append(
                [angle] + candela_values[start:end]
            )

        parts.append("\n=== Raw candela matrix ===")

        for row in table:
            parts.append(" | ".join(row))

        notes.append(
            f"Vertical angles: {n_vertical}."
        )

        notes.append(
            f"Horizontal angles: {n_horizontal}."
        )

        notes.append(
            f"Candela values: {expected_candela}."
        )

        notes.append(
            "Candela values are raw file measurements. "
            "Multiplier and tilt corrections have not "
            "been applied."
        )

        return Doc(
            name,
            "ies",
            "\n".join(parts),
            tables=[table],
            note=" ".join(notes)
        )

    except (ValueError, OverflowError) as exc:

        return Doc(
            name,
            "ies",
            text,
            note=(
                f"Structured parsing unavailable: {exc}. "
                "Raw source preserved."
            )
        )