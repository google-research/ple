"""Context and budget management (owner: P6).

`Context` holds the conversation and decides what the model sees each turn.
`Budget` tracks the task's time and the run's tokens and turns.

Starter behaviour (improve it, keep the method names):
  * render(): tool results older than the newest KEEP_FULL are cut to
    OLD_RESULT_CHARS once the history passes SOFT_LIMIT_CHARS.
  * shrink(): after the model says the context is full, cut the older half of
    long tool results for good.
Ideas for P6: a notes file the agent keeps in the container, summarising old
turns with the model, counting tokens instead of characters.
"""

from __future__ import annotations

import os
from typing import Any

SOFT_LIMIT_CHARS = int(os.environ.get("PLE_CONTEXT_CHARS", "400000"))
KEEP_FULL = 12  # newest tool results always shown in full
OLD_RESULT_CHARS = 1500
CUT_KEEP = 1000


class Context:
  """The conversation: `add(message)`, `render()` -> messages, `shrink()`."""

  def __init__(self, system: str, user: str):
    self.messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]

  def add(self, message: dict[str, Any]) -> None:
    self.messages.append(message)

  def add_user(self, text: str) -> None:
    self.add({"role": "user", "content": text})

  def add_tool_result(self, call_id: str, content: str) -> None:
    self.add({"role": "tool", "tool_call_id": call_id, "content": content})

  def size(self) -> int:
    return sum(len(str(m.get("content") or "")) for m in self.messages)

  def render(self) -> list[dict[str, Any]]:
    """Returns the messages to send this turn (the stored history is unchanged)."""
    if self.size() <= SOFT_LIMIT_CHARS:
      return self.messages
    tool_idx = [i for i, m in enumerate(self.messages) if m["role"] == "tool"]
    old = set(tool_idx[:-KEEP_FULL])
    out = []
    for i, m in enumerate(self.messages):
      c = m.get("content")
      if i in old and isinstance(c, str) and len(c) > OLD_RESULT_CHARS:
        m = {**m, "content": c[:OLD_RESULT_CHARS]
             + "\n[... older result cut to save context; run the tool again if needed]"}
      out.append(m)
    return out

  def shrink(self) -> bool:
    """Permanently cuts the older half of long tool results. False if nothing left to cut."""
    long = [i for i, m in enumerate(self.messages)
            if m["role"] == "tool" and len(str(m.get("content") or "")) > 2 * CUT_KEEP]
    if not long:
      return False
    for i in long[: max(1, len(long) // 2)]:
      self.messages[i]["content"] = (
          self.messages[i]["content"][:CUT_KEEP]
          + "\n[... cut to save context; run the tool again if needed]"
      )
    return True


class Budget:
  """Time, turns and tokens left: `left()`, `wrap_up()`, `turn()`."""

  def __init__(self, bridge: Any, wrap_up_sec: float = 240, max_turns: int | None = None):
    self.bridge = bridge
    self.wrap_up_sec = wrap_up_sec
    self.max_turns = max_turns or int(os.environ.get("PLE_MAX_TURNS", "400"))
    self.turns = 0

  def left(self) -> float | None:
    """Seconds left on the task clock, or None when untimed."""
    return self.bridge.time_left()

  def turn(self) -> None:
    self.turns += 1

  def wrap_up(self) -> bool:
    """True when the agent must stop working and write its summary."""
    left = self.left()
    return (left is not None and left < self.wrap_up_sec) or self.turns >= self.max_turns

  def call_timeout(self) -> float | None:
    """How long the next model call may take before the wrap-up starts."""
    left = self.left()
    return None if left is None else max(1.0, left - self.wrap_up_sec)

  def note(self) -> str:
    left = self.left()
    return "" if left is None else f"\n[{int(left // 60)} minutes left]"
