"""Markdown block parser and inline tokenizer for deliverable writers (owner: P9)."""

from __future__ import annotations

import re
from typing import Any

# Block types:
#   ("h1".."h6", text)
#   ("p", text)
#   ("ul" | "ol", list[str])
#   ("table", list[list[str]])
#   ("code" | "math", text)
#   ("quote", text)
#   ("hr", None)
Block = tuple[str, Any]

_INLINE_TOKEN_RE = re.compile(
    r"(\*\*\*[^*]+?\*\*\*|\*\*[^*]+?\*\*|__[^_]+?__|\*[^*\n]+?\*|(?<!\w)_[^_\n]+?_(?!\w)|`[^`\n]+?`|\[[^\]]+\]\([^)]+\))"
)


def parse_markdown(md: str) -> list[Block]:
  """Splits Markdown into structured blocks with edge-case normalization."""
  if not md or not md.strip():
    return []

  blocks: list[Block] = []
  para: list[str] = []
  lines = md.splitlines()

  def flush() -> None:
    if para:
      blocks.append(("p", " ".join(s.strip() for s in para)))
      para.clear()

  i = 0
  n = len(lines)
  while i < n:
    s = lines[i].rstrip().strip()

    if not s:
      flush()
      i += 1
      continue

    # Fenced code blocks (```lang ... ```)
    if s.startswith("```"):
      flush()
      i += 1
      code_lines: list[str] = []
      while i < n and not lines[i].strip().startswith("```"):
        code_lines.append(lines[i].rstrip())
        i += 1
      if i < n and lines[i].strip().startswith("```"):
        i += 1
      blocks.append(("code", "\n".join(code_lines)))
      continue

    # Display math blocks ($$ ... $$)
    if s.startswith("$$"):
      flush()
      if s.endswith("$$") and len(s) > 4:
        blocks.append(("math", s[2:-2].strip()))
        i += 1
      else:
        i += 1
        math_lines: list[str] = []
        while i < n and not lines[i].strip().endswith("$$"):
          math_lines.append(lines[i].rstrip())
          i += 1
        if i < n:
          tail = lines[i].strip()[:-2].strip()
          if tail:
            math_lines.append(tail)
          i += 1
        blocks.append(("math", "\n".join(math_lines).strip()))
      continue

    # Horizontal rule (---, ***, ___)
    if re.fullmatch(r"([-*_])(?:\s*\1){2,}", s):
      flush()
      blocks.append(("hr", None))
      i += 1
      continue

    # ATX Headings (# to ######)
    if m := re.match(r"^(#{1,6})\s+(.*)", s):
      flush()
      heading_text = re.sub(r"\s+#+\s*$", "", m.group(2).strip())
      blocks.append((f"h{len(m.group(1))}", heading_text))
      i += 1
      continue

    # Blockquotes (> ...)
    if s.startswith(">"):
      flush()
      quote_lines: list[str] = []
      while i < n and lines[i].strip().startswith(">"):
        quote_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
        i += 1
      blocks.append(("quote", " ".join(quote_lines).strip()))
      continue

    # Markdown Pipe Tables (| col1 | col2 |)
    if s.startswith("|") and "|" in s[1:]:
      flush()
      rows: list[list[str]] = []
      while i < n and lines[i].strip().startswith("|"):
        row_str = lines[i].strip()
        if row_str.startswith("|"):
          row_str = row_str[1:]
        if row_str.endswith("|"):
          row_str = row_str[:-1]
        cells = [c.strip() for c in row_str.split("|")]
        is_sep = (
            bool(cells)
            and any(re.fullmatch(r":?-{2,}:?", c) for c in cells)
            and all((not c) or bool(re.fullmatch(r":?-{2,}:?", c)) for c in cells)
        )
        if not is_sep:
          rows.append(cells)
        i += 1
      if rows:
        ncols = max(len(r) for r in rows)
        normalized = [r + [""] * (ncols - len(r)) for r in rows]
        blocks.append(("table", normalized))
      continue

    # Unordered lists (-, *, +)
    if re.match(r"^[-*+]\s+", s):
      flush()
      items: list[str] = []
      while i < n and re.match(r"^\s*[-*+]\s+", lines[i]):
        items.append(re.sub(r"^\s*[-*+]\s+", "", lines[i]).strip())
        i += 1
      blocks.append(("ul", items))
      continue

    # Ordered lists (1. or 1))
    if re.match(r"^\d+[.)]\s+", s):
      flush()
      items = []
      while i < n and re.match(r"^\s*\d+[.)]\s+", lines[i]):
        items.append(re.sub(r"^\s*\d+[.)]\s+", "", lines[i]).strip())
        i += 1
      blocks.append(("ol", items))
      continue

    para.append(s)
    i += 1

  flush()
  return blocks


def plain_text(text: str) -> str:
  """Strips inline Markdown markers (**bold**, *italic*, `code`, [link](url))."""
  if not text:
    return ""
  t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
  t = re.sub(r"\*\*\*(.+?)\*\*\*", r"\1", t)
  t = re.sub(r"(\*\*|__)(.+?)\1", r"\2", t)
  t = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\1", t)
  t = re.sub(r"(?<!\w)_([^_\n]+?)_(?!\w)", r"\1", t)
  t = re.sub(r"`([^`]+?)`", r"\1", t)
  return t


def tokenize_inline(text: str) -> list[tuple[str, bool, bool, bool]]:
  """Splits text into (segment, bold, italic, code) tuples."""
  tokens: list[tuple[str, bool, bool, bool]] = []
  pos = 0
  for m in _INLINE_TOKEN_RE.finditer(text):
    if m.start() > pos:
      tokens.append((text[pos:m.start()], False, False, False))
    tok = m.group(0)
    if tok.startswith("***") and tok.endswith("***"):
      tokens.append((tok[3:-3], True, True, False))
    elif (tok.startswith("**") and tok.endswith("**")) or (tok.startswith("__") and tok.endswith("__")):
      tokens.append((tok[2:-2], True, False, False))
    elif (tok.startswith("*") and tok.endswith("*")) or (tok.startswith("_") and tok.endswith("_")):
      tokens.append((tok[1:-1], False, True, False))
    elif tok.startswith("`") and tok.endswith("`"):
      tokens.append((tok[1:-1], False, False, True))
    elif tok.startswith("[") and "](" in tok:
      lm = re.match(r"^\[([^\]]+)\]\(([^)]+)\)$", tok)
      if lm:
        tokens.append((f"{lm.group(1)} ({lm.group(2)})", False, False, False))
      else:
        tokens.append((tok, False, False, False))
    pos = m.end()
  if pos < len(text):
    tokens.append((text[pos:], False, False, False))
  return tokens or [(text, False, False, False)]