
"""The tools the model can call (owner: P7).

Contract:
    box = Toolbox(bridge)
    await box.connect()                      # finds the task's MCP tools
    box.specs                                # OpenAI function-tool definitions
    box.prompt_section()                     # text for the system prompt
    await box.call(name, arguments_json)     # -> (result text, canonical args JSON)

`call` never raises: every failure comes back as an "error: ..." string so the
model can react, and the arguments are rewritten as valid JSON so the history
stays valid for strict endpoints (a malformed history means an HTTP 400).
To add a tool: add its spec to `specs` and a branch to `_run`.
"""

from __future__ import annotations

import json
from typing import Any

from ple_core import readers, taskbridge, writers
from ple_core.tools.mcp import MCPTools
from ple_core.tools.units import convert_units
from ple_core.tools.python_exec import run_python
from ple_core.tools.ifc_query import ifc_query

RESULT_CHARS = 20_000  # a longer tool result loses its middle


def tool(name: str, description: str, required: dict[str, Any], optional: dict[str, Any] | None = None):
  props = {k: (v if isinstance(v, dict) else {"type": v}) for k, v in {**required, **(optional or {})}.items()}
  return {"type": "function", "function": {
      "name": name, "description": description,
      "parameters": {"type": "object", "properties": props, "required": list(required)}}}


BASE_TOOLS = [
    tool("bash", "Run a bash command in the task container (fresh subshell each time: cd and export do not "
         "persist). Returns exit code and output. Use python3 for calculations.",
         {"command": "string"}, {"timeout_sec": {"type": "integer", "description": "default 120, max 600"}}),
    tool("read_file", "Read a text file. For PDF, Word or Excel files use read_document.",
         {"path": "string"}, {"offset": {"type": "integer", "description": "first character, default 0"}}),
    tool("write_file", "Create or overwrite a text file (parent folders are created).",
         {"path": "string", "content": "string"}),
    tool("read_document", "Read a PDF, .docx, .xlsx or .csv file as text and tables.",
         {"path": "string"}, {"pages": {"type": "string", "description": "PDF pages, e.g. '1-3,7'"} }),
    tool("write_document", "Write a deliverable from Markdown. The format follows the extension: .docx and .pdf "
         "get headings, lists and tables; .xlsx gets one sheet per '## heading' from Markdown tables or CSV "
         "lines ('=' cells become formulas); other extensions get the text as is.",
         {"path": "string", "markdown": "string"}),
    tool("convert_units", "Convert a value between units (pint syntax, e.g. 'kip*ft' to 'kN*m').",
         {"value": "number", "from_unit": "string", "to_unit": "string"}),
    tool(
        "run_python",
        "Execute Python code inside the task container and return its output and exit code.",
        {"code": "string"},
        {"timeout_sec": {
            "type": "integer",
            "description": "Execution timeout in seconds (default 30, max 600)"
        }},
    ),
    tool(
        "ifc_query",
        "Query an IFC STEP building model. Supports summary, count, list, search, and get actions.",
        {"path": "string"},
        {
            "action": {
                "type": "string",
                "description": "summary, count, list, search, or get (default summary)"
            },
            "ifc_type": {"type": "string"},
            "name": {"type": "string"},
            "entity_id": {"type": "integer"},
            "limit": {
                "type": "integer",
                "description": "Maximum results (default 20, max 100)"
            }
        },
    ),
]

MCP_TOOLS = [
    tool("mcp_find", "Find the task's MCP tools matching a query and show their parameters.", {"query": "string"}),
    tool("mcp_call", "Call one of the task's MCP tools by its full name.",
         {"name": "string", "arguments": {"type": "object"}}),
]


def clip(text: str, limit: int = RESULT_CHARS) -> str:
  if len(text) <= limit:
    return text
  half = limit // 2
  return f"{text[:half]}\n[... {len(text) - limit} characters cut ...]\n{text[-half:]}"


class Toolbox:
  def __init__(self, bridge: Any):
    self.bridge = bridge
    self.mcp = MCPTools(bridge)
    self.specs: list[dict[str, Any]] = list(BASE_TOOLS)
    self.written: list[str] = []  # files the agent wrote, for the final message

  async def connect(self) -> None:
    if self.bridge.mcp_servers:
      await self.mcp.connect()
      if self.mcp.tools:
        self.specs = self.specs + MCP_TOOLS

  def prompt_section(self) -> str:
    return self.mcp.catalog()

  async def call(self, name: str, arguments: str | None) -> tuple[str, str]:
    try:
      args = json.loads(arguments or "{}")
      if not isinstance(args, dict):
        raise TypeError("not a JSON object")
      canonical = json.dumps(args, allow_nan=False)
    except (TypeError, ValueError) as exc:
      return f"error: the arguments are not a JSON object ({exc}); send the call again", "{}"
    try:
      return clip(await self._run(name, args)), canonical
    except (taskbridge.TaskError, KeyError, ValueError, TypeError) as exc:
      return f"error: {type(exc).__name__}: {exc}", canonical
    except taskbridge.Cancelled:
      raise
    except Exception as exc:  # a tool bug must not kill the task
      return f"error: tool {name} failed: {type(exc).__name__}: {exc}", canonical

  async def _run(self, name: str, a: dict[str, Any]) -> str:
    b = self.bridge
    if name == "bash":
      r = await b.exec(a["command"], int(a.get("timeout_sec") or 120))
      extra = " (timed out)" if r.get("timed_out") else ""
      return f"exit code {r['exit_code']}{extra}\n{r['output']}"
    if name == "read_file":
      text = (await b.read_file(a["path"])).decode("utf-8", "replace")
      off = int(a.get("offset") or 0)
      return text[off:]
    if name == "write_file":
      n = await b.write_file(a["path"], a["content"])
      self._wrote(a["path"])
      return f"wrote {n} bytes to {a['path']}"
    if name == "read_document":
      return (await readers.read_doc(b, a["path"], a.get("pages"))).render(RESULT_CHARS)
    if name == "write_document":
      n = await writers.write(b, a["path"], a["markdown"])
      self._wrote(a["path"])
      return f"wrote {n} bytes to {a['path']}"
    if name == "convert_units":
      v = convert_units(a["value"], a["from_unit"], a["to_unit"])
      return f"{a['value']} {a['from_unit']} = {v:.6g} {a['to_unit']}"
    if name == "run_python":
      return await run_python(
          b,
          a["code"],
          a.get("timeout_sec", 30),
      )
    if name == "ifc_query":
      return await ifc_query(
          b,
          a["path"],
          a.get("action", "summary"),
          a.get("ifc_type"),
          a.get("name"),
          a.get("entity_id"),
          a.get("limit", 20),
      )
    if name == "mcp_find":
      return self.mcp.find(a["query"])
    if name == "mcp_call":
      inner = a.get("arguments") or {}
      if isinstance(inner, str):  # some models send the object as a JSON string
        inner = json.loads(inner)
      return await self.mcp.call(a["name"], inner)
    return f"error: there is no tool named {name}"

  def _wrote(self, path: str) -> None:
    if path not in self.written:
      self.written.append(path)
