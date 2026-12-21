from email.message import EmailMessage

import pytest

from ple_core import readers


def make_email():

    message = EmailMessage()

    message["From"] = "engineer@example.com"
    message["To"] = "contractor@example.com"
    message["Subject"] = "Engineering clarification"
    message["Date"] = "Mon, 01 Jun 2026 10:00:00 +0000"

    return message


def test_eml_plain_text():

    message = make_email()

    message.set_content(
        "Required pressure is 127.5 psig."
    )

    doc = readers.parse_bytes(
        "clarification.eml",
        message.as_bytes()
    )

    assert doc.kind == "eml"
    assert "engineering clarification" in doc.text.lower()
    assert "engineer@example.com" in doc.text
    assert "contractor@example.com" in doc.text
    assert "127.5 psig" in doc.text


@pytest.mark.parametrize(
    "encoding",
    ["base64", "quoted-printable"]
)
def test_eml_transfer_encoding(encoding):

    message = make_email()

    message.set_content(
        "Temperature: 90 °C",
        cte=encoding
    )

    doc = readers.parse_bytes(
        "encoded.eml",
        message.as_bytes()
    )

    assert doc.kind == "eml"
    assert "Temperature: 90 °C" in doc.text


def test_eml_unicode_subject():

    message = make_email()

    message.replace_header(
        "Subject",
        "Engineering revision – 90 °C"
    )

    message.set_content("Revision approved.")

    doc = readers.parse_bytes(
        "unicode.eml",
        message.as_bytes()
    )

    assert "Engineering revision – 90 °C" in doc.text


def test_eml_multipart_alternative():

    message = make_email()

    message.set_content(
        "Original plain-text body."
    )

    message.add_alternative(
        "<html><body>HTML alternative</body></html>",
        subtype="html"
    )

    doc = readers.parse_bytes(
        "multipart.eml",
        message.as_bytes()
    )

    assert doc.kind == "eml"
    assert "Original plain-text body." in doc.text
    assert "HTML alternative" not in doc.text


def test_eml_html_body():

    message = make_email()

    message.set_content(
        "<p>Engineering clarification</p>",
        subtype="html"
    )

    doc = readers.parse_bytes(
        "html.eml",
        message.as_bytes()
    )

    assert doc.kind == "eml"
    assert "Engineering clarification" in doc.text
    assert "HTML" in doc.note


def test_eml_attachment_metadata():

    message = make_email()

    message.set_content(
        "See attached engineering specification."
    )

    message.add_attachment(
        b"Example attachment content",
        maintype="application",
        subtype="octet-stream",
        filename="specification.bin"
    )

    doc = readers.parse_bytes(
        "attachment.eml",
        message.as_bytes()
    )

    assert doc.kind == "eml"
    assert "specification.bin" in doc.text
    assert "1 attachment(s)" in doc.note


def test_eml_malformed():

    doc = readers.parse_bytes(
        "broken.eml",
        b"\x00\x01\x02"
    )

    assert doc.kind == "binary"


def test_eml_empty_body():

    message = make_email()
    message.set_content("")

    doc = readers.parse_bytes(
        "empty.eml",
        message.as_bytes()
    )

    assert doc.kind == "eml"
    assert "No non-empty text body" in doc.note