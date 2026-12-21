"""Context and budget management (owner: P6).

`Context` holds the conversation and decides what the model sees each turn.
`Budget` tracks the task's time and the run's tokens and turns.

Upgrades over the starter module (100% backward-compatible with existing
`tests/test_contracts.py` and `ple_core/loop.py` callers):
  * Pinned engineering memory (`set_pinned`, `pin_note`) injected into the
    system prompt during `render()` so it is never truncated by `render()` or
    `shrink()`, while keeping `len(render()) == len(messages)` and staying
    cache-friendly on message index 0.
  * Cache-friendly compaction in `render()`: prefix-stable below
    `SOFT_LIMIT_CHARS`; above it, keeps the newest `KEEP_FULL` tool results
    verbatim, collapses duplicate older tool outputs to a one-line placeholder
    pointing to the latest copy, and trims other long older tool results with
    head (~60%) + tail (~40%) so tracebacks and final values survive.
  * Progressive, pairing-safe `shrink()` on `ContextFull` (HTTP 400): collapses
    older duplicates, then progressively compacts tool results with head+tail,
    returning `False` only when nothing shrinkable remains.
  * Native phase sub-budgets via `Budget.sub_budget(...)` that enforce a shorter
    phase deadline and `max_turns` while still respecting the global task clock
    and rolling token usage up to the parent.
  * Cumulative token tracking (`record_usage`), repeated failing tool-call
    stall detection (`record_call`), and turn-budget warnings in `note()`.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any

SOFT_LIMIT_CHARS = int(os.environ.get("PLE_CONTEXT_CHARS", "400000"))
KEEP_FULL = 12  # newest tool results always shown in full
OLD_RESULT_CHARS = 1500
CUT_KEEP = 1000

HEAD_RATIO = 0.6  # fraction of kept chars taken from the start
SHRINK_FLOOR = 500  # final progressive shrink threshold
MIN_SHRINK_KEEP = 300  # kept chars in the final progressive shrink stage
MIN_DUPLICATE_CHARS = 80  # skip collapsing tiny identical outputs
STALL_THRESHOLD = 3  # consecutive identical failing calls before nudging

_DUPLICATE_PREFIX = "[... duplicate tool output ("
_TRAILING_BUDGET_NOTE_RE = re.compile(
    r"(?:\n\[(?:\d+ minutes? left[^\]]*|warning: \d+ turns? left[^\]]*)\])+$"
)
_ERROR_PREFIX_RE = re.compile(r"^\s*error(?::|\s)", re.I)
_NONZERO_EXIT_RE = re.compile(
    r"^\s*exit(?:_code| code)?[=:\s]+([1-9]\d*|-\d+)\b", re.I
)


def _head_tail(text: str, keep_chars: int, reason: str) -> str:
  """Keeps the head (~60%) and tail (~40%) of `text` without expanding it."""
  if len(text) <= keep_chars:
    return text
  head_len = max(1, int(keep_chars * HEAD_RATIO))
  tail_len = max(1, keep_chars - head_len)
  omitted = len(text) - head_len - tail_len
  if omitted <= 0:
    return text
  candidate = (
      f"{text[:head_len]}"
      f"\n[... {omitted} chars cut ({reason}); run the tool again if needed ...]\n"
      f"{text[-tail_len:]}"
  )
  return candidate if len(candidate) < len(text) else text


def _is_placeholder(text: str) -> bool:
  return text.startswith(_DUPLICATE_PREFIX)


def _dedup_key(content: str) -> str:
  """Normalizes tool output for duplicate detection by stripping budget notes."""
  return _TRAILING_BUDGET_NOTE_RE.sub("", content)


def _duplicate_placeholder(orig_len: int, latest_call_id: str | None) -> str:
  ref = f"tool_call_id={latest_call_id}" if latest_call_id else "later message"
  return (
      f"{_DUPLICATE_PREFIX}{orig_len} chars); "
      f"see latest identical copy ({ref}) ...]"
  )


def _canonical_args(args: str | None) -> str:
  raw = (args or "").strip()
  if not raw:
    return "{}"
  try:
    parsed = json.loads(raw)
    return json.dumps(parsed, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
  except (TypeError, ValueError):
    return raw


def _is_error_result(result: str) -> bool:
  text = result or ""
  if _ERROR_PREFIX_RE.search(text):
    return True
  if _NONZERO_EXIT_RE.search(text):
    return True
  if "Traceback (most recent call last):" in text:
    return True
  return False


class Context:
  """The conversation: `add(message)`, `render()` -> messages, `shrink()`."""

  def __init__(self, system: str, user: str):
    self.messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    self._pinned: dict[str, str] = {}
    self._pinned_notes: list[str] = []

  def add(self, message: dict[str, Any]) -> None:
    self.messages.append(message)

  def add_user(self, text: str) -> None:
    self.add({"role": "user", "content": text})

  def add_tool_result(self, call_id: str, content: str) -> None:
    self.add({"role": "tool", "tool_call_id": call_id, "content": content})

  def set_pinned(self, key: str, text: str) -> None:
    """Stores or updates a named pinned section (empty text clears it)."""
    norm_key = str(key).strip()
    if not norm_key:
      return
    cleaned = (text or "").strip()
    if not cleaned:
      self._pinned.pop(norm_key, None)
    else:
      self._pinned[norm_key] = cleaned

  def pin_note(self, text: str) -> None:
    """Appends a short note to pinned engineering memory (deduplicated)."""
    cleaned = (text or "").strip()
    if cleaned and cleaned not in self._pinned_notes:
      self._pinned_notes.append(cleaned)

  def _format_pinned(self) -> str:
    if not self._pinned and not self._pinned_notes:
      return ""
    sections = ["## Pinned Engineering Memory"]
    for key, val in self._pinned.items():
      sections.append(f"### {key}\n{val}")
    if self._pinned_notes:
      notes_body = "\n".join(f"- {note}" for note in self._pinned_notes)
      sections.append(f"### notes\n{notes_body}")
    return "\n\n" + "\n\n".join(sections)

  def _inject_pinned(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pinned = self._format_pinned()
    if not pinned or not messages:
      return messages
    out = list(messages)
    first = out[0]
    content = first.get("content")
    if isinstance(content, str):
      new_content: Any = content + pinned
    elif content is None:
      new_content = pinned.lstrip()
    elif isinstance(content, list):
      new_content = [*content, {"type": "text", "text": pinned}]
    else:
      new_content = str(content) + pinned
    out[0] = {**first, "content": new_content}
    return out

  def _latest_tool_outputs(self) -> dict[str, tuple[int, str | None]]:
    """Maps normalized tool output -> (latest message index, tool_call_id)."""
    latest: dict[str, tuple[int, str | None]] = {}
    for i, m in enumerate(self.messages):
      if m.get("role") != "tool":
        continue
      c = m.get("content")
      if not isinstance(c, str) or _is_placeholder(c):
        continue
      key = _dedup_key(c)
      if len(key) >= MIN_DUPLICATE_CHARS:
        latest[key] = (i, m.get("tool_call_id"))
    return latest

  def size(self) -> int:
    msg_chars = sum(len(str(m.get("content") or "")) for m in self.messages)
    return msg_chars + len(self._format_pinned())

  def render(self) -> list[dict[str, Any]]:
    """Returns the messages to send this turn (the stored history is unchanged)."""
    if self.size() <= SOFT_LIMIT_CHARS:
      return self._inject_pinned(self.messages)

    tool_idx = [i for i, m in enumerate(self.messages) if m.get("role") == "tool"]
    keep_full = set(tool_idx[-KEEP_FULL:]) if KEEP_FULL > 0 else set()
    old = set(tool_idx) - keep_full
    latest_by_key = self._latest_tool_outputs()

    out: list[dict[str, Any]] = []
    for i, m in enumerate(self.messages):
      c = m.get("content")
      if i in old and isinstance(c, str) and not _is_placeholder(c):
        key = _dedup_key(c)
        latest = latest_by_key.get(key)
        if latest is not None and latest[0] > i:
          ph = _duplicate_placeholder(len(c), latest[1])
          if len(ph) < len(c):
            m = {**m, "content": ph}
        elif len(c) > OLD_RESULT_CHARS:
          compacted = _head_tail(c, OLD_RESULT_CHARS, "older result cut to save context")
          if len(compacted) < len(c):
            m = {**m, "content": compacted}
      out.append(m)
    return self._inject_pinned(out)

  def shrink(self) -> bool:
    """Progressively compacts tool results in place while preserving pairing.

    Never drops messages, never touches `tool_calls` / `tool_call_id`, and never
    modifies system, user, or pinned engineering memory. Returns `False` only
    when nothing shrinkable remains.
    """
    saved_total = 0

    # Stage 1: collapse older identical tool outputs to a one-line placeholder.
    latest_by_key = self._latest_tool_outputs()
    for i, m in enumerate(self.messages):
      if m.get("role") != "tool":
        continue
      c = m.get("content")
      if not isinstance(c, str) or _is_placeholder(c):
        continue
      key = _dedup_key(c)
      latest = latest_by_key.get(key)
      if latest is not None and latest[0] > i:
        ph = _duplicate_placeholder(len(c), latest[1])
        if len(ph) < len(c):
          self.messages[i] = {**m, "content": ph}
          saved_total += len(c) - len(ph)

    if saved_total >= 2 * CUT_KEEP:
      return True

    # Stage 2: head+tail compact the older half of long tool results.
    long_idx = [
        i
        for i, m in enumerate(self.messages)
        if m.get("role") == "tool"
        and isinstance(m.get("content"), str)
        and not _is_placeholder(m["content"])
        and len(m["content"]) > 2 * CUT_KEEP
    ]
    if long_idx:
      changed = False
      for i in long_idx[: max(1, len(long_idx) // 2)]:
        m = self.messages[i]
        c = m["content"]
        compacted = _head_tail(c, CUT_KEEP, "cut to save context")
        if len(compacted) < len(c):
          self.messages[i] = {**m, "content": compacted}
          changed = True
      if changed:
        return True

    # Stage 3: deeper progressive head+tail pass for medium-sized tool results.
    medium_idx = [
        i
        for i, m in enumerate(self.messages)
        if m.get("role") == "tool"
        and isinstance(m.get("content"), str)
        and not _is_placeholder(m["content"])
        and len(m["content"]) > SHRINK_FLOOR
    ]
    if medium_idx:
      changed = False
      for i in medium_idx[: max(1, len(medium_idx) // 2)]:
        m = self.messages[i]
        c = m["content"]
        compacted = _head_tail(c, MIN_SHRINK_KEEP, "cut to save context")
        if len(compacted) < len(c):
          self.messages[i] = {**m, "content": compacted}
          changed = True
      if changed:
        return True

    return saved_total > 0


class Budget:
  """Time, turns and tokens left: `left()`, `wrap_up()`, `turn()`."""

  def __init__(
      self,
      bridge: Any,
      wrap_up_sec: float = 240,
      max_turns: int | None = None,
      *,
      phase_deadline: float | None = None,
      phase_wrap_up_sec: float | None = None,
      _parent: Budget | None = None,
  ):
    self.bridge = bridge
    self.wrap_up_sec = wrap_up_sec
    self.max_turns = (
        max_turns if max_turns is not None else int(os.environ.get("PLE_MAX_TURNS", "400"))
    )
    self.turns = 0
    self.phase_deadline = phase_deadline
    self.phase_wrap_up_sec = (
        wrap_up_sec if phase_wrap_up_sec is None else phase_wrap_up_sec
    )
    self._parent = _parent

    self.calls = 0
    self.input_tokens = 0
    self.output_tokens = 0
    self.cached_tokens = 0

    self._last_fail_sig: tuple[str, str] | None = None
    self._fail_streak = 0

  def _phase_left(self) -> float | None:
    if self.phase_deadline is None:
      return None
    return self.phase_deadline - time.monotonic()

  def sub_budget(
      self,
      *,
      phase_deadline: float | None = None,
      share: float | None = None,
      max_turns: int | None = None,
      phase_wrap_up_sec: float | None = None,
  ) -> Budget:
    """Returns a child `Budget` bound to the global clock and optional phase slice."""
    if share is not None and not (0.0 < share <= 1.0):
      raise ValueError("share must be in (0, 1]")

    deadline = phase_deadline
    if deadline is None and share is not None:
      parent_left = self.left()
      if parent_left is not None:
        usable = max(0.0, parent_left - self.wrap_up_sec)
        deadline = time.monotonic() + (usable * share)

    if self.phase_deadline is not None:
      deadline = self.phase_deadline if deadline is None else min(self.phase_deadline, deadline)

    if phase_wrap_up_sec is not None:
      child_phase_wrap = phase_wrap_up_sec
    elif deadline is not None:
      alloc = max(0.0, deadline - time.monotonic())
      child_phase_wrap = (
          min(self.wrap_up_sec, alloc * 0.15)
          if alloc < self.wrap_up_sec
          else self.wrap_up_sec
      )
    else:
      child_phase_wrap = self.wrap_up_sec

    return Budget(
        self.bridge,
        wrap_up_sec=self.wrap_up_sec,
        max_turns=self.max_turns if max_turns is None else max_turns,
        phase_deadline=deadline,
        phase_wrap_up_sec=child_phase_wrap,
        _parent=self,
    )

  def left(self) -> float | None:
    """Seconds left (minimum of global task clock and phase deadline), or None."""
    global_left = self.bridge.time_left()
    phase_left = self._phase_left()
    if global_left is None:
      return phase_left
    if phase_left is None:
      return global_left
    return min(global_left, phase_left)

  def turn(self) -> None:
    self.turns += 1

  def record_usage(self, usage: dict[str, int]) -> None:
    """Tracks cumulative token usage and calls, rolling up to any parent budget."""
    inp = int(
        usage.get("input")
        or usage.get("input_tokens")
        or usage.get("prompt_tokens")
        or 0
    )
    out = int(
        usage.get("output")
        or usage.get("output_tokens")
        or usage.get("completion_tokens")
        or 0
    )
    cached = int(
        usage.get("cache_read")
        or usage.get("cached_tokens")
        or usage.get("cache_read_input_tokens")
        or 0
    )
    self.calls += 1
    self.input_tokens += inp
    self.output_tokens += out
    self.cached_tokens += cached
    if self._parent is not None:
      self._parent.record_usage(usage)

  def record_call(self, name: str, args: str, result: str) -> str:
    """Tracks tool calls and nudges the agent when the same failing call repeats."""
    if _is_error_result(result):
      sig = (name, _canonical_args(args))
      if sig == self._last_fail_sig:
        self._fail_streak += 1
      else:
        self._last_fail_sig = sig
        self._fail_streak = 1
      if self._fail_streak >= STALL_THRESHOLD:
        return (
            f"\n[stall warning: '{name}' failed {self._fail_streak} times in a row "
            "with the same arguments; stop repeating it and try a different approach "
            "or inspect the error first]"
        )
      return ""
    self._last_fail_sig = None
    self._fail_streak = 0
    return ""

  def wrap_up(self) -> bool:
    """True when the agent must stop working and write its summary."""
    if self.turns >= self.max_turns:
      return True
    global_left = self.bridge.time_left()
    if global_left is not None and global_left < self.wrap_up_sec:
      return True
    phase_left = self._phase_left()
    if phase_left is not None and phase_left < self.phase_wrap_up_sec:
      return True
    return False

  def call_timeout(self) -> float | None:
    """How long the next model call may take before the wrap-up starts."""
    limits: list[float] = []
    global_left = self.bridge.time_left()
    if global_left is not None:
      limits.append(global_left - self.wrap_up_sec)
    phase_left = self._phase_left()
    if phase_left is not None:
      limits.append(phase_left - self.phase_wrap_up_sec)
    if not limits:
      return None
    return max(1.0, min(limits))

  def note(self) -> str:
    """Concise time-left note plus a warning when close to `max_turns`."""
    parts: list[str] = []
    global_left = self.bridge.time_left()
    phase_left = self._phase_left()
    if (
        self.phase_deadline is not None
        and phase_left is not None
        and global_left is not None
        and phase_left < global_left
    ):
      parts.append(
          f"{max(0, int(phase_left // 60))} minutes left in phase "
          f"({max(0, int(global_left // 60))}m total)"
      )
    else:
      left = self.left()
      if left is not None:
        parts.append(f"{max(0, int(left // 60))} minutes left")

    turns_left = max(0, self.max_turns - self.turns)
    warn_at = max(5, int(self.max_turns * 0.1))
    if turns_left <= warn_at:
      suffix = "" if turns_left == 1 else "s"
      parts.append(f"warning: {turns_left} turn{suffix} left")

    return "" if not parts else "\n[" + "; ".join(parts) + "]"
