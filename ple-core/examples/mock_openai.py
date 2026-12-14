"""A rule-based stand-in for an OpenAI-compatible model (owner: P1). Local testing only.

    python examples/mock_openai.py --port 8901

It answers /v1/chat/completions without any real model, so `kit check` can
test the build, listen, smoke, MCP and cancel stages of our harness for free.
It only knows the kit's own check tasks:
  * smoke: "Create a file named `X` ... content is the single line: Y" -> write it
  * mcp:   "tool named `T`" -> mcp_call the tool, then write its answer
  * long tasks (the cancel test) -> keep running `sleep 20` until cancelled
  * anything else -> reply "OK"
It is NOT a model: never use it for eval runs or artifacts.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def first_user(messages):
  return next((m.get("content") or "" for m in messages if m.get("role") == "user"), "")


def text_of(content):
  if isinstance(content, list):
    return "".join(p.get("text", "") for p in content if isinstance(p, dict))
  return content or ""


def decide(body):
  msgs = body.get("messages") or []
  task = text_of(first_user(msgs))
  tools = {t["function"]["name"] for t in body.get("tools") or []}
  results = [text_of(m.get("content")) for m in msgs if m.get("role") == "tool"]
  if body.get("tool_choice") == "none" or not tools:
    return {"content": "done"}
  file_m = re.search(r"file named `([^`]+)`", task)
  if file_m and "secret_word" not in task:  # smoke
    line = re.search(r"single line:\s*\n\s*\n?(\S+)", task)
    if not results:
      return call("write_file", {"path": file_m.group(1), "content": (line.group(1) if line else "") + "\n"})
    return {"content": "done"}
  tool_m = re.search(r"tool named `([^`]+)`", task)
  if file_m and tool_m:  # mcp
    if not results:
      if "mcp_call" not in tools:
        return {"content": "no MCP tools offered"}
      return call("mcp_call", {"name": f"apps__{tool_m.group(1)}", "arguments": {}})
    if len(results) == 1:
      # the tool's answer is the first line; the harness may append notes like "[5 minutes left]"
      lines = [ln.strip() for ln in results[0].splitlines() if ln.strip()]
      word = lines[0].split()[0] if lines else ""
      return call("write_file", {"path": file_m.group(1), "content": word + "\n"})
    return {"content": "done"}
  if len(task) > 150 or re.search(r"at least \d+ words|several steps", task):  # long: work until cancelled
    return call("bash", {"command": "sleep 20; echo still working"})
  return {"content": "OK"}


_n = 0


def call(name, args):
  global _n
  _n += 1
  return {"content": None, "tool_calls": [{"id": f"call_{_n}", "type": "function",
                                           "function": {"name": name, "arguments": json.dumps(args)}}]}


class Handler(BaseHTTPRequestHandler):
  def log_message(self, *a):
    pass

  def reply(self, code, obj):
    data = json.dumps(obj).encode()
    self.send_response(code)
    self.send_header("Content-Type", "application/json")
    self.send_header("Content-Length", str(len(data)))
    self.end_headers()
    self.wfile.write(data)

  def do_GET(self):
    if self.path.rstrip("/").endswith("/models"):
      return self.reply(200, {"object": "list", "data": [{"id": "mock", "object": "model"}]})
    self.reply(404, {"error": {"message": "not found"}})

  def do_POST(self):
    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
    if not self.path.rstrip("/").endswith("/chat/completions"):
      return self.reply(404, {"error": {"message": "not found"}})
    if body.get("stream"):
      return self.reply(400, {"error": {"message": "the mock does not stream"}})
    msg = decide(body)
    print(f"[mock] {len(body.get('messages') or [])} msgs -> "
          f"{msg.get('content') or msg['tool_calls'][0]['function']['name']}", flush=True)
    self.reply(200, {
        "id": f"mock-{time.time_ns()}", "object": "chat.completion", "created": int(time.time()),
        "model": body.get("model", "mock"),
        "choices": [{"index": 0, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop",
                     "message": {"role": "assistant", **msg}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
    })


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--host", default="127.0.0.1")
  ap.add_argument("--port", type=int, default=8901)
  a = ap.parse_args()
  print(f"mock model on http://{a.host}:{a.port}/v1", flush=True)
  ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
  main()
