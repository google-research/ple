"""Shared data types passed between parts (owner: P1).

Keep these small and stable: every part imports them.
"""

from __future__ import annotations

import dataclasses
from typing import Any


@dataclasses.dataclass
class Doc:
  """A document read by `readers.read_doc` (P3)."""

  path: str
  kind: str  # pdf | xlsx | docx | csv | text | image | binary
  text: str = ""  # plain text, ready to show the model
  tables: list[list[list[str]]] = dataclasses.field(default_factory=list)
  pages: int | None = None
  note: str = ""  # anything the model should know (truncated, scanned, ...)

  def render(self, max_chars: int = 30_000) -> str:
    """Returns the document as one string for the model, clipped."""
    head = f"[{self.kind}] {self.path}"
    if self.pages:
      head += f" ({self.pages} pages)"
    if self.note:
      head += f"\nnote: {self.note}"
    body = self.text
    if len(body) > max_chars:
      half = max_chars // 2
      body = (
          body[:half]
          + f"\n[... {len(body) - max_chars} characters cut; read a page range"
          " to see them ...]\n"
          + body[-half:]
      )
    return f"{head}\n\n{body}"


@dataclasses.dataclass
class Issue:
  """A problem the verifier (P8) found in the work so far."""

  severity: str  # "error" must be fixed; "warning" should be looked at
  where: str  # a file path, or "final_message", or "general"
  message: str

  def __str__(self) -> str:
    return f"[{self.severity}] {self.where}: {self.message}"


@dataclasses.dataclass
class Checklist:
  """What the task asks for, pulled out of the instruction (P8 builds it)."""

  deliverables: list[str]  # file paths the task names as outputs
  formats: list[str]  # file formats the task mentions (docx, xlsx, pdf, ...)
  discipline: str  # structural | civil | electrical | mechanical | general
  requirements: list[str] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class Reply:
  """One model reply, normalised by `model_client` (P1)."""

  message: dict[str, Any]  # the assistant turn, to append to the history as is
  text: str
  tool_calls: list[dict[str, Any]]
  finish_reason: str | None
  usage: dict[str, int] = dataclasses.field(default_factory=dict)

  @property
  def cut_off(self) -> bool:
    return self.finish_reason == "length"
