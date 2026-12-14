"""P1: protocol behaviour the evaluator scores us on.

A task that never sends `done` or `error` scores 0, so after a `cancel` the
harness must still finish with `done` (within the evaluator's 10 s grace).
"""

import asyncio
import socket

from fake_evaluator import run_task
from ple_core import taskbridge
from ple_core.types import Reply


class StuckModel:
  """Writes a partial summary, then a model call that never returns."""

  model = "stuck"

  def __init__(self):
    self.calls = 0

  async def chat(self, bridge, messages, tools=None, tool_choice="auto", timeout_sec=None):
    self.calls += 1
    if self.calls == 1:
      call = {"id": "c1", "type": "function", "function": {"name": "bash", "arguments": '{"command": "echo hi"}'}}
      return Reply(message={"role": "assistant", "content": "Working on it.", "tool_calls": [call]},
                   text="Working on it.", tool_calls=[call], finish_reason="tool_calls")
    await asyncio.sleep(3600)


def free_port():
  with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    return s.getsockname()[1]


def test_cancel_still_ends_in_done(tmp_path, monkeypatch):
  import harness

  monkeypatch.setattr(harness, "make_model", StuckModel)

  async def go():
    port = free_port()
    server = asyncio.create_task(taskbridge.serve_forever(harness.solve, port))
    try:
      return await run_task(f"ws://127.0.0.1:{port}", str(tmp_path), "Write output/a.md",
                            verbose=False, cancel_after=1.0)
    finally:
      server.cancel()

  out = asyncio.run(go())
  assert out["ended_by"] == "done"
  assert out["ended_at"] - out["cancelled_at"] < 10
  assert out["final_message"] == "Working on it."  # the best summary so far is kept


def test_crash_in_strategy_reports_error_not_silence(tmp_path, monkeypatch):
  import harness

  class Boom:
    async def chat(self, *a, **k):
      raise RuntimeError("boom")

  monkeypatch.setattr(harness, "make_model", Boom)

  async def go():
    port = free_port()
    server = asyncio.create_task(taskbridge.serve_forever(harness.solve, port))
    try:
      return await run_task(f"ws://127.0.0.1:{port}", str(tmp_path), "task", verbose=False)
    finally:
      server.cancel()

  out = asyncio.run(go())
  assert out["ended_by"] in ("done", "error")
