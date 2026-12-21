"""Plain-text and source-code readers (owner: P3)."""

from __future__ import annotations

import codecs

from ple_core.types import Doc


def decode_text(data: bytes) -> tuple[str, str]:

    """Decode text while preserving its original content."""

    # UTF-32 must be checked before UTF-16 because
    # some byte order marks overlap.
    if data.startswith(
        (
            codecs.BOM_UTF32_LE,
            codecs.BOM_UTF32_BE
        )
    ):
        encoding = "utf-32"
        text = data.decode(encoding)

    elif data.startswith(
        (
            codecs.BOM_UTF16_LE,
            codecs.BOM_UTF16_BE
        )
    ):
        encoding = "utf-16"
        text = data.decode(encoding)

    elif data.startswith(codecs.BOM_UTF8):

        encoding = "utf-8-sig"
        text = data.decode(encoding)

    else:

        try:
            encoding = "utf-8"
            text = data.decode(encoding)

        except UnicodeDecodeError:

            try:
                encoding = "cp1252"
                text = data.decode(encoding)

            except UnicodeDecodeError:

                encoding = "latin-1"
                text = data.decode(encoding)

    # Reject obvious binary content.
    if "\x00" in text:

        raise ValueError(
            "Unexpected null bytes in text content"
        )

    control_count = sum(
        1 for char in text
        if (
            ord(char) < 32
            or 127 <= ord(char) <= 159
        )
        and char not in "\t\r\n\f\v"
    )

    if control_count > max(
        3, int(len(text) * 0.02)
    ):

        raise ValueError(
            "Excessive binary control characters"
        )

    return text, encoding


def parse_text(
    name: str,
    data: bytes
) -> Doc:

    """Read plain text without modifying or executing it."""

    text, encoding = decode_text(data)

    notes = [
        f"Encoding: {encoding}.",
        f"Lines: {len(text.splitlines())}.",
        f"Characters: {len(text)}."
    ]

    if encoding in ("cp1252", "latin-1"):

        notes.append(
            "Legacy encoding fallback; "
            "original encoding is not verified."
        )

    if not text:

        notes.append("Empty text file.")

    return Doc(
        name,
        "text",
        text,
        note=" ".join(notes)
    )