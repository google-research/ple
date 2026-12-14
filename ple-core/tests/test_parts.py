import asyncio

import pytest

from ple_core import context, playbooks, readers, verify, writers
from ple_core.bridge import LocalBridge
from ple_core.tools import Toolbox
from ple_core.tools.units import convert_units

MD = """# Report
Some **text**.

| Item | Value |
|---|---|
| M | 56.25 |
| V | =B2*2 |

- one
- two
"""


@pytest.mark.parametrize("ext", ["docx", "pdf", "xlsx"])
def test_writers_roundtrip_through_readers(ext):
  data = writers.render(f"out.{ext}", MD)
  doc = readers.parse_bytes(f"out.{ext}", data)
  assert doc.kind == ext
  assert "56.25" in doc.text


def test_xlsx_formula_kept():
  doc = readers.parse_bytes("a.xlsx", writers.render("a.xlsx", MD))
  assert "=B2*2" in doc.text


def test_readers_csv_and_binary():
  assert readers.parse_bytes("a.csv", b"a,b\n1,2\n").tables == [[["a", "b"], ["1", "2"]]]
  assert readers.parse_bytes("a.bin", b"\x00\x01\x02").kind == "binary"
  assert readers.parse_bytes("bad.pdf", b"not a pdf").kind == "binary"
  assert readers.parse_pages("2-3,5", 4) == [1, 2]


def test_units():
  assert convert_units(1, "kip*ft", "kN*m") == pytest.approx(1.35582, rel=1e-4)
  with pytest.raises(ValueError):
    convert_units(1, "m", "kg")


def test_discipline():
  assert playbooks.detect_discipline("Size the feeder cable and breaker for the panel") == "electrical"
  assert playbooks.detect_discipline("Check the steel beam moment and deflection") == "structural"
  assert playbooks.detect_discipline("Estimate settlement of the foundation on clay soil") == "civil"
  assert playbooks.detect_discipline("Size the chiller and duct airflow") == "mechanical"


def test_checklist():
  c = verify.extract_checklist(
      "Read /app/files/in/spec.pdf. Write the memo to /app/files/out/output/memo.docx and a table to results.csv.")
  assert "/app/files/out/output/memo.docx" in c.deliverables
  assert "results.csv" in c.deliverables
  assert "docx" in c.formats


def test_context_shrink_and_render():
  ctx = context.Context("sys", "task")
  for i in range(30):
    ctx.add_tool_result(str(i), "x" * 50_000)
  assert len(ctx.render()) == len(ctx.messages)
  assert ctx.shrink()
  assert len(ctx.messages[2]["content"]) < 2000


def test_toolbox_and_verify(tmp_path):
  async def go():
    b = LocalBridge(tmp_path, "task", verbose=False)
    box = Toolbox(b)
    out, args = await box.call("write_document", '{"path": "output/r.docx", "markdown": "# Hi\\nok"}')
    assert "wrote" in out and box.written == ["output/r.docx"]
    out, args = await box.call("bash", "not json")
    assert out.startswith("error") and args == "{}"
    out, _ = await box.call("read_document", '{"path": "output/r.docx"}')
    assert "Hi" in out
    out, _ = await box.call("nope", "{}")
    assert "no tool" in out
    c = verify.extract_checklist("Write output/r.docx and output/missing.md")
    issues = await verify.verify(b, c, "Wrote r.docx")
    assert [i.where for i in issues if i.severity == "error"] == ["output/missing.md"]
  asyncio.run(go())
