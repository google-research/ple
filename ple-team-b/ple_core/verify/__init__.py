"""Verifier (owner: P8).

Contract:
    extract_checklist(instruction) -> Checklist
    await verify(bridge, checklist, final_message) -> list[Issue]
    issues_prompt(issues) -> str     a message asking the agent to fix them

Starter checks (cheap and deterministic):
  * every deliverable path the task names exists, is not empty, and opens
    (docx / xlsx / pdf are parsed with the P3 readers);
  * the final message is not empty and names each deliverable.
Ideas for P8: re-run the agent's calculation scripts and compare numbers,
unit checks with pint, a model-based reviewer against the playbook, checking
that every numbered requirement in the task is answered.
"""

from __future__ import annotations

import pathlib
import re
import shlex
from typing import Any

from ple_core import playbooks, readers
from ple_core.types import Checklist, Issue

FORMATS = ("docx", "xlsx", "pdf", "csv", "md", "txt", "json", "ifc", "dxf", "py", "pptx", "yaml")
# A path-like token with a file extension.
PATH_RE = re.compile(r"(?<![\w/.-])((?:/|\./)?(?:[\w.-]+/)*[\w.-]+\.(?:%s))\b" % "|".join(FORMATS), re.I)
OUTPUT_WORDS = re.compile(
    r"\b(write|save|produce|deliver|deliverable|output|submit|create|generate|prepare|export|place|put)\b",
    re.I,
)
OUTPUT_DIRS = re.compile(r"(^|/)(output|outputs|submission|deliverables?|results?)/", re.I)


def extract_checklist(instruction: str) -> Checklist:
  """Finds the deliverable paths and formats the task asks for."""
  deliverables: list[str] = []
  for sentence in re.split(r"(?<=[.!?])\s+|\n", instruction):
    for m in PATH_RE.finditer(sentence):
      path = m.group(1).rstrip(".")
      if OUTPUT_DIRS.search(path) or OUTPUT_WORDS.search(sentence):
        if path not in deliverables:
          deliverables.append(path)
  text = instruction.lower()
  formats = [f for f in FORMATS if re.search(r"\b\.?%s\b" % f, text)]
  reqs = [m.group(0).strip() for m in re.finditer(r"(?m)^\s*(?:\d+[.)]|[-*•])\s+.+$", instruction)]
  return Checklist(deliverables, formats, playbooks.detect_discipline(instruction), reqs[:40])


async def _size(bridge: Any, path: str) -> int | None:
  r = await bridge.exec(f"test -f {shlex.quote(path)} && wc -c < {shlex.quote(path)}", 30)
  if r.get("exit_code") != 0:
    return None
  try:
    return int(r["output"].strip().split()[-1])
  except (ValueError, IndexError):
    return None


async def verify(bridge: Any, checklist: Checklist, final_message: str) -> list[Issue]:
  issues: list[Issue] = []
  for path in checklist.deliverables:
    size = await _size(bridge, path)
    if size is None:
      issues.append(Issue("error", path, "the task asks for this file but it does not exist"))
      continue
    if size == 0:
      issues.append(Issue("error", path, "the file is empty"))
      continue
    ext = pathlib.PurePosixPath(path).suffix.lower()
    if ext in (".docx", ".xlsx", ".pdf"):
      doc = readers.parse_bytes(path, await bridge.read_file(path))
      if doc.kind == "binary":
        issues.append(Issue("error", path, f"the file does not open: {doc.note}"))
      elif not doc.text.strip():
        issues.append(Issue("warning", path, "the file opens but holds no text"))
  if not final_message.strip():
    issues.append(Issue("error", "final_message", "the final summary is empty"))
  else:
    for path in checklist.deliverables:
      if pathlib.PurePosixPath(path).name not in final_message:
        issues.append(Issue("warning", "final_message", f"the summary does not mention {path}"))
  return issues


def issues_prompt(issues: list[Issue]) -> str:
  lines = "\n".join(f"- {i}" for i in issues)
  return (
      "A check of your work found these problems:\n"
      f"{lines}\n\n"
      "Fix every [error], look at each [warning], re-open the deliverables to "
      "confirm, then reply with your final summary (no tool call)."
  )
