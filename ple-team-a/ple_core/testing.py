"""Offline test doubles: a scripted model that needs no key and costs nothing.

Used by examples/dry_run.py and tests/ to run the whole pipeline. It follows a
fixed script written for examples/toy_task (a simply supported beam check), so
it only proves the plumbing works, not that the agent is smart.
"""

from __future__ import annotations

import json
from typing import Any

from ple_core.types import Reply

REPORT = """# Beam check: B-1

## Basis
- Simply supported beam, uniform load.
- M = w L^2 / 8, V = w L / 2.

## Results
| Quantity | Value | Unit |
|---|---|---|
| Span L | {L} | m |
| Load w | {w} | kN/m |
| Moment M | {M:.2f} | kN*m |
| Shear V | {V:.2f} | kN |
| Capacity Mr | {Mr} | kN*m |
| D/C ratio | {dc:.2f} | - |

## Conclusion
The beam is **{verdict}** (D/C = {dc:.2f}).
"""

CALC = (
    "python3 -c \"import csv;r={k:float(v) for k,v in csv.reader(open('input/beam.csv'))};"
    "L,w,Mr=r['span_m'],r['load_kN_per_m'],r['capacity_kNm'];M=w*L*L/8;"
    "print(L,w,Mr,M,w*L/2,M/Mr)\""
)


class ScriptedModel:
  model = "scripted"

  def __init__(self):
    self.calls = 0

  async def chat(self, bridge: Any, messages: list[dict[str, Any]], tools=None,
                 tool_choice: str = "auto", timeout_sec: float | None = None) -> Reply:
    self.calls += 1
    await bridge.usage(self.model, 1000, 100, 0)
    results = [m for m in messages if m["role"] == "tool"]
    last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    step = len(results)
    if tool_choice == "none" or "check of your work" in str(last_user) or step >= 4:
      return self._text("Wrote output/report.docx: beam B-1 check with moment, shear and D/C ratio. "
                        "See the report for the basis and results.")
    if step == 0:
      return self._tool("bash", {"command": "ls -R"})
    if step == 1:
      return self._tool("read_document", {"path": "input/beam.csv"})
    if step == 2:
      return self._tool("bash", {"command": CALC})
    # step 3: write the report from the numbers the calculation printed
    nums = [float(x) for x in results[2]["content"].split("\n", 1)[1].split()[:6]]
    L, w, Mr, M, V, dc = nums
    md = REPORT.format(L=L, w=w, M=M, V=V, Mr=Mr, dc=dc, verdict="adequate" if dc <= 1 else "NOT adequate")
    return self._tool("write_document", {"path": "output/report.docx", "markdown": md})

  def _tool(self, name: str, args: dict[str, Any]) -> Reply:
    call = {"id": f"call_{self.calls}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}
    msg = {"role": "assistant", "content": None, "tool_calls": [call]}
    return Reply(message=msg, text="", tool_calls=[call], finish_reason="tool_calls")

  def _text(self, text: str) -> Reply:
    return Reply(message={"role": "assistant", "content": text}, text=text, tool_calls=[], finish_reason="stop")
