"""The agreed interfaces between parts. If you must change one, agree it with
every part that calls it first, then update this file in the same PR."""

import inspect

from ple_core import bridge, context, loop, model_client, playbooks, readers, tools, verify, writers
from ple_core.types import Checklist, Doc, Issue, Reply


def params(fn):
  return list(inspect.signature(fn).parameters)


def test_p1_platform():
  for name in ("exec", "read_file", "write_file", "http", "log", "usage", "time_left"):
    assert hasattr(bridge.LocalBridge, name)
  assert params(model_client.ModelClient.chat)[:4] == ["self", "bridge", "messages", "tools"]
  assert callable(model_client.make_model)


def test_p2_p10_loop():
  assert params(loop.run_loop) == ["bridge", "model", "ctx", "budget", "toolbox"]
  assert inspect.iscoroutinefunction(loop.run_loop)


def test_p3_readers():
  assert params(readers.parse_bytes)[:2] == ["name", "data"]
  assert params(readers.read_doc)[:2] == ["bridge", "path"]
  assert isinstance(readers.parse_bytes("a.txt", b"hi"), Doc)


def test_p4_playbooks():
  assert playbooks.detect_discipline("") == "general"
  for d in playbooks.DISCIPLINES + ("general",):
    assert isinstance(playbooks.playbook(d), str) and playbooks.playbook(d)


def test_p6_context():
  for name in ("add", "add_user", "add_tool_result", "render", "shrink"):
    assert hasattr(context.Context, name)
  for name in ("left", "wrap_up", "turn", "call_timeout", "note"):
    assert hasattr(context.Budget, name)


def test_p7_tools():
  names = {s["function"]["name"] for s in tools.BASE_TOOLS}
  assert {"bash", "read_file", "write_file", "read_document", "write_document", "convert_units"} <= names
  assert params(tools.Toolbox.call) == ["self", "name", "arguments"]


def test_p8_verify():
  assert isinstance(verify.extract_checklist("x"), Checklist)
  assert params(verify.verify) == ["bridge", "checklist", "final_message"]
  assert isinstance(Issue("error", "x", "y"), Issue)


def test_p9_writers():
  assert params(writers.render) == ["path", "markdown"]
  assert params(writers.write) == ["bridge", "path", "markdown"]
  assert params(writers.final_message) == ["summary", "files"]


def test_reply_type():
  r = Reply(message={}, text="", tool_calls=[], finish_reason="length")
  assert r.cut_off
