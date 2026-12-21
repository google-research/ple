"""Unit tests for P6 Context & Budget upgrades (`ple_core/context.py`)."""

from __future__ import annotations

import time

import pytest

from ple_core import context
from ple_core.context import Budget, Context


class _FakeBridge:
  def __init__(self, remaining: float | None):
    self.remaining = remaining

  def time_left(self) -> float | None:
    return self.remaining


def _pairing_signature(messages: list[dict]) -> list[tuple]:
  """Extracts assistant tool_calls IDs and tool message tool_call_ids in order."""
  sig = []
  for m in messages:
    role = m.get("role")
    if role == "assistant" and m.get("tool_calls"):
      sig.append(("assistant", tuple(c["id"] for c in m["tool_calls"])))
    elif role == "tool":
      sig.append(("tool", m.get("tool_call_id")))
  return sig


def _add_tool_turn(ctx: Context, call_id: str, name: str, args: str, result: str) -> None:
  ctx.add({
      "role": "assistant",
      "content": None,
      "tool_calls": [{
          "id": call_id,
          "type": "function",
          "function": {"name": name, "arguments": args},
      }],
  })
  ctx.add_tool_result(call_id, result)


# ---------------------------------------------------------------------------
# Pinned engineering memory
# ---------------------------------------------------------------------------

def test_pinned_memory_order_update_clear_and_dedup():
  ctx = Context("sys prompt", "task prompt")
  ctx.set_pinned("workspace_files", "a.pdf\nb.xlsx")
  ctx.set_pinned("deliverables", "- output/report.docx")
  ctx.set_pinned("constraints", "D/C <= 1.0")
  ctx.pin_note("Units are kN and m")
  ctx.pin_note("Units are kN and m")  # duplicate ignored
  ctx.pin_note("Verify steel grade A992")

  rendered = ctx.render()
  assert len(rendered) == len(ctx.messages)
  # Stored messages are never mutated
  assert ctx.messages[0]["content"] == "sys prompt"

  sys_text = rendered[0]["content"]
  assert "workspace_files" in sys_text
  assert "deliverables" in sys_text
  assert "constraints" in sys_text
  assert sys_text.index("workspace_files") < sys_text.index("deliverables") < sys_text.index("constraints")
  assert sys_text.count("Units are kN and m") == 1
  assert "Verify steel grade A992" in sys_text

  # Updating in place keeps deterministic order; empty text removes key
  ctx.set_pinned("deliverables", "- output/final.pdf")
  ctx.set_pinned("constraints", "   ")
  updated = ctx.render()[0]["content"]
  assert "output/final.pdf" in updated
  assert "output/report.docx" not in updated
  assert "### constraints" not in updated
  assert updated.index("workspace_files") < updated.index("deliverables")


def test_pinned_memory_survives_render_compaction_and_shrink(monkeypatch):
  monkeypatch.setattr(context, "SOFT_LIMIT_CHARS", 500)
  ctx = Context("sys", "task")
  ctx.set_pinned("verified_numbers", "M = 56.25 kN*m; V = 22.5 kN; D/C = 0.75")
  ctx.pin_note("Never overwrite input/beam.csv")

  for i in range(20):
    _add_tool_turn(ctx, f"c{i}", "bash", "{}", f"HEAD_{i} " + ("x" * 3000) + f" TAIL_{i}")

  rendered = ctx.render()
  assert len(rendered) == len(ctx.messages)
  assert "M = 56.25 kN*m; V = 22.5 kN; D/C = 0.75" in rendered[0]["content"]
  assert "Never overwrite input/beam.csv" in rendered[0]["content"]

  while ctx.shrink():
    pass

  after = ctx.render()
  assert len(after) == len(ctx.messages)
  assert "M = 56.25 kN*m; V = 22.5 kN; D/C = 0.75" in after[0]["content"]
  assert "Never overwrite input/beam.csv" in after[0]["content"]


def test_no_pinned_memory_leaves_system_unchanged():
  ctx = Context("plain system", "plain user")
  rendered = ctx.render()
  assert rendered[0]["content"] == "plain system"
  assert rendered is not None
  assert len(rendered) == 2


# ---------------------------------------------------------------------------
# Smarter, cache-friendly compaction in render() and shrink()
# ---------------------------------------------------------------------------

def test_render_prefix_stable_below_soft_limit(monkeypatch):
  monkeypatch.setattr(context, "SOFT_LIMIT_CHARS", 1_000_000)
  monkeypatch.setattr(context, "KEEP_FULL", 1)
  ctx = Context("sys", "task")
  repeated = "FILE_LIST:\n" + ("item_row_data_12345\n" * 20)
  for i in range(5):
    _add_tool_turn(ctx, f"c{i}", "bash", "{}", repeated)
  _add_tool_turn(ctx, "c_long", "read_file", "{}", "START_" + ("a" * 5000) + "_END")

  r1 = ctx.render()
  ctx.add_user("follow up question")
  r2 = ctx.render()

  # Everything before the new message is untouched (cache-friendly prefix)
  assert r1 == r2[: len(r1)]
  assert r2[3]["content"] == repeated  # duplicate NOT collapsed below limit


def test_render_head_tail_and_keep_full(monkeypatch):
  monkeypatch.setattr(context, "SOFT_LIMIT_CHARS", 2000)
  monkeypatch.setattr(context, "KEEP_FULL", 2)
  monkeypatch.setattr(context, "OLD_RESULT_CHARS", 1000)

  ctx = Context("sys", "task")
  old_long = "HEAD_MARKER_" + ("m" * 4000) + "_TAIL_TRACEBACK_42"
  new_long_1 = "NEW1_HEAD_" + ("n" * 2500) + "_NEW1_TAIL"
  new_long_2 = "NEW2_HEAD_" + ("p" * 2500) + "_NEW2_TAIL"

  _add_tool_turn(ctx, "old_0", "bash", "{}", old_long)
  _add_tool_turn(ctx, "new_1", "bash", "{}", new_long_1)
  _add_tool_turn(ctx, "new_2", "bash", "{}", new_long_2)

  rendered = ctx.render()
  assert len(rendered) == len(ctx.messages)
  assert _pairing_signature(rendered) == _pairing_signature(ctx.messages)

  old_rendered = rendered[3]["content"]
  assert "HEAD_MARKER_" in old_rendered
  assert "_TAIL_TRACEBACK_42" in old_rendered
  assert len(old_rendered) < len(old_long)

  # Original stored history is unchanged by render()
  assert ctx.messages[3]["content"] == old_long

  # Newest KEEP_FULL tool results stay verbatim
  assert rendered[5]["content"] == new_long_1
  assert rendered[7]["content"] == new_long_2


def test_render_collapses_duplicate_older_outputs_even_with_budget_notes(monkeypatch):
  monkeypatch.setattr(context, "SOFT_LIMIT_CHARS", 500)
  monkeypatch.setattr(context, "KEEP_FULL", 1)

  ctx = Context("sys", "task")
  body = "beam.csv\nplan.pdf\nresults.xlsx\n" * 20
  _add_tool_turn(ctx, "ls_1", "bash", '{"command":"ls"}', body + "\n[55 minutes left]")
  _add_tool_turn(ctx, "ls_2", "bash", '{"command":"ls"}', body + "\n[50 minutes left]")
  _add_tool_turn(ctx, "ls_3", "bash", '{"command":"ls"}', body + "\n[40 minutes left; warning: 3 turns left]")

  rendered = ctx.render()
  assert "duplicate tool output" in rendered[3]["content"]
  assert "tool_call_id=ls_3" in rendered[3]["content"]
  assert "duplicate tool output" in rendered[5]["content"]
  assert "tool_call_id=ls_3" in rendered[5]["content"]
  # Newest copy stays intact
  assert body in rendered[7]["content"]


def test_shrink_progressive_head_tail_preserves_pairing_and_terminates():
  ctx = Context("sys", "task")
  for i in range(6):
    payload = f"START_{i}_" + (chr(ord("a") + i) * 6000) + f"_END_{i}"
    _add_tool_turn(ctx, f"call_{i}", "bash", '{"command":"run"}', payload)

  original_sig = _pairing_signature(ctx.messages)
  steps = 0
  while ctx.shrink():
    steps += 1
    assert steps < 30, "shrink() must terminate cleanly"
    assert _pairing_signature(ctx.messages) == original_sig

  assert steps >= 2
  # Verify head and tail markers survived progressive compaction
  assert "START_0_" in ctx.messages[3]["content"]
  assert "_END_0" in ctx.messages[3]["content"]
  assert len(ctx.messages[3]["content"]) < 600
  # Calling shrink again returns False
  assert ctx.shrink() is False


def test_shrink_collapses_large_duplicates_first():
  ctx = Context("sys", "task")
  big = "ROW_DATA_" * 1000
  _add_tool_turn(ctx, "dup_1", "read_file", "{}", big)
  _add_tool_turn(ctx, "dup_2", "read_file", "{}", big)
  _add_tool_turn(ctx, "uniq_3", "bash", "{}", "UNIQ_" + ("z" * 4000) + "_END")

  assert ctx.shrink() is True
  assert "duplicate tool output" in ctx.messages[3]["content"]
  assert "tool_call_id=dup_2" in ctx.messages[3]["content"]
  assert ctx.messages[5]["content"] == big  # latest duplicate preserved on first pass


# ---------------------------------------------------------------------------
# Phase sub-budgets
# ---------------------------------------------------------------------------

def test_sub_budget_phase_deadline_and_global_clock():
  bridge = _FakeBridge(1000.0)
  parent = Budget(bridge, wrap_up_sec=240.0, max_turns=300)

  # Exact p2/strategy-b calling pattern
  child = parent.sub_budget(
      phase_deadline=time.monotonic() + 120.0,
      max_turns=5,
      phase_wrap_up_sec=20.0,
  )
  assert child.left() is not None and child.left() <= 120.0
  assert child.call_timeout() is not None and child.call_timeout() <= 100.0
  assert child.wrap_up() is False

  # Turn limit is per-phase and does not consume parent's turns
  for _ in range(5):
    child.turn()
  assert child.wrap_up() is True
  assert parent.turns == 0
  assert parent.wrap_up() is False

  # Global clock wins when shorter than phase deadline
  bridge.remaining = 200.0  # below parent wrap_up_sec=240
  fresh_child = parent.sub_budget(
      phase_deadline=time.monotonic() + 500.0,
      max_turns=10,
      phase_wrap_up_sec=10.0,
  )
  assert fresh_child.wrap_up() is True
  assert fresh_child.left() == pytest.approx(200.0)


def test_sub_budget_share_and_validation():
  bridge = _FakeBridge(1240.0)  # 1000s usable after 240s wrap_up
  parent = Budget(bridge, wrap_up_sec=240.0, max_turns=200)

  child = parent.sub_budget(share=0.25, max_turns=20)
  assert child.left() is not None
  assert 240.0 <= child.left() <= 251.0
  assert child.wrap_up() is False

  with pytest.raises(ValueError):
    parent.sub_budget(share=0.0)
  with pytest.raises(ValueError):
    parent.sub_budget(share=1.5)


def test_sub_budget_untimed_bridge():
  bridge = _FakeBridge(None)
  parent = Budget(bridge, max_turns=100)
  child = parent.sub_budget(share=0.5, max_turns=2)
  assert child.left() is None
  assert child.call_timeout() is None
  assert child.wrap_up() is False
  child.turn()
  child.turn()
  assert child.wrap_up() is True


# ---------------------------------------------------------------------------
# Token usage, stall detection, and note()
# ---------------------------------------------------------------------------

def test_record_usage_and_parent_rollup():
  parent = Budget(_FakeBridge(600.0))
  child = parent.sub_budget(max_turns=10)

  parent.record_usage({"input": 100, "output": 20, "cache_read": 50})
  child.record_usage({"input_tokens": 300, "output_tokens": 40, "cached_tokens": 100})

  assert child.calls == 1
  assert child.input_tokens == 300
  assert child.output_tokens == 40
  assert child.cached_tokens == 100

  assert parent.calls == 2
  assert parent.input_tokens == 400
  assert parent.output_tokens == 60
  assert parent.cached_tokens == 150


def test_record_call_stall_detection():
  budget = Budget(_FakeBridge(600.0))

  # Key order in JSON args should normalize to the same signature
  assert budget.record_call("bash", '{"b":2,"a":1}', "exit code 1\nboom") == ""
  assert budget.record_call("bash", '{"a": 1, "b": 2}', "exit code 1\nboom") == ""
  nudge = budget.record_call("bash", '{"a":1,"b":2}', "error: command failed")
  assert "stall warning" in nudge.lower()
  assert "3 times" in nudge

  # Success resets streak
  assert budget.record_call("bash", '{"a":1,"b":2}', "exit code 0\nok") == ""
  assert budget.record_call("bash", '{"a":1,"b":2}', "exit code 1\nboom") == ""
  assert budget.record_call("bash", '{"a":1,"b":2}', "Traceback (most recent call last):\nValueError") == ""
  # Different args resets streak
  assert budget.record_call("bash", '{"a":9,"b":2}', "exit code 2\nfail") == ""
  # Normal output with word "error" and exit code 0 is NOT treated as failure
  assert budget.record_call("bash", '{"a":9,"b":2}', "exit code 0\nno error found") == ""


def test_note_shows_time_phase_and_turn_warning():
  bridge = _FakeBridge(1800.0)  # 30m total
  parent = Budget(bridge, wrap_up_sec=240.0, max_turns=20)
  assert parent.note() == "\n[30 minutes left]"

  # Close to max_turns (warn_at = max(5, 2) = 5)
  parent.turns = 17
  note = parent.note()
  assert "30 minutes left" in note
  assert "3 turns left" in note

  # Phase note when phase deadline is tighter than global clock
  child = parent.sub_budget(phase_deadline=time.monotonic() + 300.0, max_turns=10)
  child_note = child.note()
  assert "in phase" in child_note
  assert "30m total" in child_note

  # Untimed bridge with plenty of turns returns empty string
  untimed = Budget(_FakeBridge(None), max_turns=50)
  assert untimed.note() == ""
  untimed.turns = 49
  assert "1 turn left" in untimed.note()
