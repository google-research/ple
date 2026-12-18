"""The task's MCP servers (owner: P7).

Some tasks serve project apps (documents, spreadsheets, email, CAD) as MCP
tool servers inside the task container. We reach them through `bridge.http`
using the kit's `taskbridge.MCPClient`. A catalog can hold hundreds of tools,
so the model sees only their names and finds schemas with `mcp_find`.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ple_core import taskbridge


class MCPTools:
  def __init__(self, bridge: Any):
    self.bridge = bridge
    # "server__tool" -> (client, tool spec)
    self.tools: dict[str, tuple[Any, dict[str, Any]]] = {}

  async def connect(self) -> None:
    for spec in self.bridge.mcp_servers:
      name, url = spec.get("name") or "mcp", spec.get("url")
      if not url:
        continue
      client = taskbridge.MCPClient(self.bridge, url)
      try:
        await client.initialize()
        found = await client.list_tools()
      except Exception as exc:
        await self.bridge.log(f"MCP server {name} unavailable: {exc}")
        continue
      for t in found:
        self.tools[f"{name}__{t['name']}"] = (client, t)
      await self.bridge.log(f"MCP server {name}: {len(found)} tools")

  def catalog(self) -> str:
    if not self.tools:
      return ""
    lines = [f"- {n}: {(t.get('description') or '').strip().splitlines()[0][:100] if t.get('description') else ''}"
             for n, (_, t) in self.tools.items()]
    return (
        "\n\nThe task also serves project applications as MCP tools. Call mcp_find to see a "
        "tool's parameters, then mcp_call to use it. Tools:\n" + "\n".join(lines[:600])
    )

  def find(self, query: str) -> str:
    words = [w for w in re.split(r"\W+", query.lower()) if w]

    def score(item):
      n, (_, t) = item
      hay = (n + " " + (t.get("description") or "")).lower()
      return sum(hay.count(w) for w in words)

    best = sorted(self.tools.items(), key=score, reverse=True)[:8]
    return "\n\n".join(
        f"{n}\n{t.get('description') or ''}\nparameters: {json.dumps(t.get('inputSchema') or {})[:4000]}"
        for n, (_, t) in best
    ) or "no MCP tools"

  async def call(self, name: str, arguments: dict[str, Any]) -> str:
    if name not in self.tools:
      return f"error: no MCP tool named {name}; use mcp_find"
    client, t = self.tools[name]
    result = await client.call_tool(t["name"], arguments)
    parts = []
    for c in result.get("content") or []:
      if c.get("type") == "text":
        parts.append(c.get("text", ""))
      else:
        parts.append(f"[{c.get('type')} content]")
    if result.get("structuredContent") and not parts:
      parts.append(json.dumps(result["structuredContent"])[:50_000])
    prefix = "error: " if result.get("isError") else ""
    return prefix + "\n".join(parts)
