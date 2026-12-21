"""Email document reader (owner: P3)."""

from __future__ import annotations

from email import policy
from email.parser import BytesParser

from ple_core.types import Doc
from ple_core.readers.text_reader import decode_text


MAX_EML_BYTES = 10_000_000
MAX_MIME_PARTS = 256


def _decode_body(part) -> tuple[str, str]:

    """Decode MIME transfer encoding and character encoding."""

    payload = part.get_payload(decode=True)

    if payload is None:
        raw = part.get_payload()

        if isinstance(raw, str):
            return raw, "Body returned as text."

        return "", "No readable MIME payload."

    charset = (
        part.get_content_charset()
        or "ascii"
    )

    try:

        return (
            payload.decode(charset),
            f"Body encoding: {charset}."
        )

    except (UnicodeError, LookupError):

        text, encoding = decode_text(payload)

        return (
            text,
            f"Body encoding fallback: {encoding}; "
            "declared encoding could not be used."
        )


def parse_eml(name: str, data: bytes) -> Doc:

    """Extract email headers, body and attachment metadata."""

    if len(data) > MAX_EML_BYTES:

        raise ValueError(
            "EML file exceeds parsing safety limit"
        )

    message = BytesParser(
        policy=policy.default
    ).parsebytes(data)

    # Avoid interpreting arbitrary binary content
    # as a valid email message.
    if not any(
        header in message
        for header in (
            "From",
            "To",
            "Subject",
            "Date",
            "Message-ID",
            "Content-Type"
        )
    ):

        raise ValueError(
            "No recognizable email headers"
        )

    sections = []
    notes = []
    tables = []

    # 1. Preserve decoded email headers.
    headers = ["=== EMAIL HEADERS ==="]

    for key, value in message.items():

        headers.append(
            f"{key}: {value}"
        )

    sections.append(
        "\n".join(headers)
    )

    # 2. Prefer plain-text body over HTML alternatives.
    body = message.get_body(
        preferencelist=("plain", "html")
    )

    body_text = ""

    if body is not None:

        try:

            body_text, body_note = _decode_body(
                body
            )

            notes.append(body_note)

            if body.get_content_type() == "text/html":

                sections.append(
                    "=== EMAIL BODY: HTML SOURCE ===\n"
                    + body_text
                )

                notes.append(
                    "HTML body preserved as raw markup; "
                    "not rendered or executed."
                )

            else:

                sections.append(
                    "=== EMAIL BODY ===\n"
                    + body_text
                )

        except Exception as exc:

            notes.append(
                "Email body extraction error: "
                f"{type(exc).__name__}: {exc}"
            )

    if not body_text.strip():

        notes.append(
            "No non-empty text body extracted."
        )

    if message.is_multipart():

        notes.append(
            "Preferred MIME body selected; "
            "alternative bodies are not repeated."
        )

    # 3. Collect attachment metadata only.
    attachments = []

    stack = [message]
    processed_parts = 0

    while stack:

        if processed_parts >= MAX_MIME_PARTS:

            notes.append(
                "MIME part limit reached; "
                "attachment metadata may be incomplete."
            )

            break

        part = stack.pop()

        processed_parts += 1

        filename = part.get_filename()

        disposition = (
            part.get_content_disposition()
        )

        content_type = part.get_content_type()

        is_attachment = (
            part is not message
            and (
                disposition == "attachment"
                or filename is not None
                or content_type == "message/rfc822"
            )
        )

        if is_attachment:

            payload = part.get_payload(decode=True)

            size = (
                str(len(payload))
                if isinstance(payload, bytes)
                else "unknown"
            )

            attachments.append([
                filename or "(unnamed attachment)",
                content_type,
                size
            ])

            # Do not process attached content.
            continue

        if part.is_multipart():

            children = list(part.iter_parts())

            stack.extend(reversed(children))

    # 4. Include attachment inventory.
    if attachments:

        rows = [
            ["Filename", "Content type", "Size (bytes)"]
        ] + attachments

        tables.append(rows)

        sections.append(
            "=== ATTACHMENTS ===\n"
            + "\n".join(
                " | ".join(row)
                for row in rows
            )
        )

        notes.append(
            "Attachment metadata extracted; "
            "attachment contents were not parsed."
        )

    notes.append(
        f"{len(attachments)} attachment(s)."
    )

    if message.defects:

        notes.append(
            f"{len(message.defects)} MIME parser defect(s)."
        )

    return Doc(
        name,
        "eml",
        "\n\n".join(sections),
        tables=tables,
        note=" ".join(notes)
    )