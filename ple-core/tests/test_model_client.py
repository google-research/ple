"""P1: the model client against a fake OpenAI-compatible endpoint (no key, no network)."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from ple_core import model_client
from ple_core.bridge import LocalBridge
from ple_core.model_client import ContextFull, ModelClient, ModelError

OK = {"id": "x", "object": "chat.completion", "created": 0, "model": "m",
      "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "hi"}}],
      "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10,
                "prompt_tokens_details": {"cached_tokens": 2}}}
TOOL = {**OK, "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
    "role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function",
                                                           "function": {"name": "bash", "arguments": "{}"}}]}}]}


class FakeServer:
  """Answers each request with the next (status, body) in `script`, recording requests."""

  def __init__(self, script):
    self.script, self.requests = list(script), []
    outer = self

    class H(BaseHTTPRequestHandler):
      def log_message(self, *a):
        pass

      def do_POST(self):
        outer.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        status, body = outer.script.pop(0) if outer.script else (200, OK)
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
    self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"

  def close(self):
    self.httpd.shutdown()


@pytest.fixture
def run(tmp_path, monkeypatch):
  monkeypatch.setattr(model_client, "RETRY_WAITS", (0, 0, 0))
  servers = []

  def go(script, model="gemini-test", messages=None, tools=None):
    srv = FakeServer(script)
    servers.append(srv)
    client = ModelClient(model=model, base_url=srv.url, api_key="k", sdk_retries=0)
    bridge = LocalBridge(tmp_path, "t", verbose=False)
    msgs = messages or [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    reply = asyncio.run(client.chat(bridge, msgs, tools))
    return reply, srv, bridge

  yield go
  for s in servers:
    s.close()


def err(msg):
  return {"error": {"message": msg, "type": "invalid_request_error"}}


def test_ok_and_usage(run):
  reply, srv, bridge = run([(200, OK)])
  assert reply.text == "hi" and reply.finish_reason == "stop"
  assert bridge.tokens == {"input": 7, "output": 3, "cache_read": 2, "calls": 1}
  assert srv.requests[0]["reasoning_effort"] == "high"


def test_tool_call_kept_as_returned(run):
  reply, _, _ = run([(200, TOOL)], tools=[{"type": "function", "function": {"name": "bash", "parameters": {}}}])
  assert reply.tool_calls[0]["function"]["name"] == "bash"
  assert reply.message["role"] == "assistant"


def test_retries_rate_limit_and_server_errors(run):
  reply, srv, _ = run([(429, err("slow down")), (503, err("busy")), (200, OK)])
  assert reply.text == "hi" and len(srv.requests) == 3


def test_context_full_is_raised(run):
  with pytest.raises(ContextFull):
    run([(400, err("This model's maximum context length is 128000 tokens"))])


def test_plain_400_is_not_retried(run):
  with pytest.raises(ModelError):
    run([(400, err("Invalid value for tool_choice")), (200, OK)])


def test_gives_up_after_retries(run):
  with pytest.raises(ModelError):
    run([(500, err("x"))] * 5)


def test_claude_gets_cache_marks_and_max_effort(run):
  _, srv, _ = run([(200, OK)], model="claude-opus-5-5")
  req = srv.requests[0]
  assert req["reasoning_effort"] == "max"
  assert req["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
  assert req["messages"][-1]["content"][0]["cache_control"] == {"type": "ephemeral"}


def test_effort_can_be_turned_off(run, monkeypatch):
  monkeypatch.setenv("REASONING_EFFORT", "none")
  _, srv, _ = run([(200, OK)])
  assert "reasoning_effort" not in srv.requests[0]
