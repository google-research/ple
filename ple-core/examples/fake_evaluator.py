"""A tiny stand-in for the PLE evaluator, for testing a harness without Docker.

It connects to a running serve.py over the real WebSocket protocol
(docs/protocol.md), sends one task, carries out the harness's exec /
read_file / write_file requests on a local folder, and returns the final
message. It is much simpler than the real evaluator (no sandbox, no MCP), so
always confirm with `kit check` before trusting a change.

    result = asyncio.run(run_task("ws://127.0.0.1:8765", root, instruction))
"""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any

import websockets

from ple_core.bridge import LocalBridge, TaskError


async def _answer(bridge: LocalBridge, req: dict[str, Any]) -> dict[str, Any]:
  kind, rid = req.get("type"), req.get("id")
  try:
    if kind == "exec":
      r = await bridge.exec(req["command"], int(req.get("timeout_sec") or 120))
      return {"type": "result", "id": rid, **r}
    if kind == "read_file":
      data = await bridge.read_file(req["path"])
      return {"type": "result", "id": rid, "ok": True, "size": len(data), "truncated": False,
              "content_b64": base64.b64encode(data).decode()}
    if kind == "write_file":
      raw = base64.b64decode(req.get("content_b64") or "")
      n = await bridge.write_file(req["path"], raw, bool(req.get("append")))
      return {"type": "result", "id": rid, "ok": True, "size": n}
    if kind == "http":
      return {"type": "result", "id": rid, "ok": False, "error": "no MCP servers in the fake evaluator"}
    return {"type": "result", "id": rid, "ok": False, "error": f"unknown request type {kind}"}
  except (TaskError, KeyError, OSError) as exc:
    return {"type": "result", "id": rid, "ok": False, "error": str(exc)}


async def run_task(url: str, root: str, instruction: str, workdir: str = "/app",
                   timeout_sec: int = 3600, verbose: bool = True,
                   cancel_after: float | None = None) -> dict[str, Any]:
  """Runs one task; returns {"final_message", "logs", "usage", "requests", "ended_by"}."""
  bridge = LocalBridge(root, instruction, workdir, verbose=False)
  out: dict[str, Any] = {"final_message": None, "logs": [], "usage": [], "requests": 0, "ended_by": None}
  ws = None
  for _ in range(150):  # the harness may still be starting (the evaluator allows 120 s)
    try:
      ws = await websockets.connect(url, max_size=16 << 20, ping_interval=None)
      break
    except OSError:
      await asyncio.sleep(0.2)
  if ws is None:
    raise ConnectionError(f"could not connect to {url}")
  async with ws:
    await ws.send(json.dumps({
        "type": "task", "protocol": 1, "session": "local-dry-run",
        "instruction": instruction, "workdir": workdir,
        "limits": {"agent_timeout_sec": timeout_sec, "exec_timeout_sec": 600,
                   "max_output_bytes": 100000, "max_write_bytes": 10000000},
        "mcp_servers": [],
    }))
    pending: set[asyncio.Task] = set()

    async def reply(req):
      await ws.send(json.dumps(await _answer(bridge, req)))

    async def cancel_later():
      # Like the evaluator at the time limit: send cancel, then allow 10 s for done.
      await asyncio.sleep(cancel_after)
      out["cancelled_at"] = asyncio.get_running_loop().time()
      await ws.send(json.dumps({"type": "cancel", "reason": "timeout"}))
      await asyncio.sleep(10)
      await ws.close()

    if cancel_after is not None:
      canceller = asyncio.create_task(cancel_later())
      pending.add(canceller)

    async for frame in ws:
      msg = json.loads(frame)
      kind = msg.get("type")
      if kind in ("exec", "read_file", "write_file", "http"):
        out["requests"] += 1
        if verbose:
          detail = msg.get("command") or msg.get("path") or msg.get("url")
          print(f"  -> {kind}: {str(detail)[:120]}")
        t = asyncio.create_task(reply(msg))
        pending.add(t)
        t.add_done_callback(pending.discard)
      elif kind == "log":
        out["logs"].append(msg.get("text"))
        if verbose:
          print(f"  [log] {str(msg.get('text'))[:160]}")
      elif kind == "usage":
        out["usage"].append(msg)
      elif kind in ("done", "error"):
        out["ended_by"] = kind
        out["final_message"] = msg.get("final_message") or msg.get("message")
        out["ended_at"] = asyncio.get_running_loop().time()
        break
    for t in pending:
      t.cancel()
  return out
