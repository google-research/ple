"""The reference agent loop (owners: P2 for Team A, P10 for Team B).

    final = await run_loop(bridge, model, ctx, budget, toolbox)

Plan -> act -> observe: call the model, run each tool call it makes, feed the
results back, until it answers without a tool call. That answer is the
final message. Each team builds its own strategy in its own harness.py on top
of this loop (or replaces it).

Safety rules built in (taken from the kit's `minimal` sample):
  * every non-empty reply updates `bridge.final_message`, which taskbridge
    sends if time runs out first;
  * shortly before the deadline the model is asked for its summary with
    tool_choice="none";
  * an empty or cut-off reply gets "continue" up to MAX_NUDGES times;
  * a context-full error shrinks the history and retries.
"""

from __future__ import annotations

import asyncio
from typing import Any

from ple_core.context import Budget, Context
from ple_core.model_client import ContextFull
from ple_core.tools import Toolbox

WRAP_UP = "Time is almost up. Stop working and reply with your final summary now."
MAX_NUDGES = 3


async def run_loop(bridge: Any, model: Any, ctx: Context, budget: Budget, toolbox: Toolbox) -> str:
  nudges, head = 0, ""
  wrapped = False
  while True:
    wrap = budget.wrap_up()
    if wrap and not wrapped:
      ctx.add_user(WRAP_UP)
      wrapped = True
    try:
      reply = await model.chat(
          bridge, ctx.render(), toolbox.specs,
          tool_choice="none" if wrap else "auto",
          timeout_sec=None if wrap else budget.call_timeout(),
      )
    except asyncio.TimeoutError:
      continue  # the wrap-up started during the call: ask again for the summary
    except ContextFull:
      if ctx.shrink():
        await bridge.log("context full: cut old tool results")
        continue
      raise
    budget.turn()
    text = head + reply.text
    if text:
      bridge.final_message = text
    if wrap or not reply.tool_calls:
      if wrap or (reply.text and not reply.cut_off) or nudges >= MAX_NUDGES:
        if reply.text:
          ctx.add(reply.message)  # so a strategy can continue the conversation
        return bridge.final_message
      nudges, head = nudges + 1, text
      if reply.text:
        ctx.add(reply.message)
      ctx.add_user("Your reply was cut off; continue where it stopped." if reply.cut_off
                   else "Continue the task, and finish with your summary.")
      continue
    nudges, head = 0, ""
    ctx.add(reply.message)
    for call in reply.message["tool_calls"]:
      fn = call["function"]
      await bridge.log(f"{fn['name']} {str(fn.get('arguments'))[:200]}")
      content, fn["arguments"] = await toolbox.call(fn["name"], fn.get("arguments"))
      ctx.add_tool_result(call["id"], content)
    ctx.messages[-1]["content"] += budget.note()
