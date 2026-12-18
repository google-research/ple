"""The LLM client (owner: P1).

Talks to the model through the OpenAI Chat Completions API, which all eleven
Google-sponsored models support. The evaluator sets OPENAI_BASE_URL,
OPENAI_API_KEY and MODEL_NAME (docs/models.md), so the entry holds no keys.

Rules this file enforces, because breaking them costs score:
  * An HTTP 400 from the model counts as a harness failure. We never send a
    request we know is malformed, and a 400 that says "context full" is turned
    into `ContextFull` so the caller can shrink the history and try again.
  * Rate limits (429), timeouts and 5xx errors are retried with backoff.
  * Every call's token usage is reported to the evaluator (`bridge.usage`).
"""

from __future__ import annotations

import asyncio
import os
import re
from typing import Any

from ple_core.types import Reply

# Seconds between retries once the SDK's own quick retries are used up.
RETRY_WAITS = (5, 15, 30, 60, 120)
# How endpoints word a 400 saying the conversation no longer fits.
CONTEXT_FULL = re.compile(
    r"context.?(length|window)|prompt is too long|maximum prompt length"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
# Highest reasoning level per model family (Gemini refuses "max").
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")


class ContextFull(Exception):
  """The conversation no longer fits the model's context window."""


class ModelError(Exception):
  """The model call failed and retrying will not help."""


def default_effort(model: str) -> str | None:
  env = os.environ.get("REASONING_EFFORT")
  if env:
    return None if env.lower() == "none" else env
  return "max" if any(m in model.lower() for m in MAX_EFFORT_MODELS) else "high"


def mark_cache(model: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Marks the system prompt and newest message for Claude prompt caching.

  Other providers cache automatically. Returns a copy; the stored history is
  left as it is.
  """
  if "claude" not in model.lower() or not messages:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {**m, "content": [{"type": "text", "text": content,
                                  "cache_control": {"type": "ephemeral"}}]}
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


class ModelClient:
  """`chat(bridge, messages, tools)` -> `Reply`. The only way parts call the LLM."""

  def __init__(
      self,
      model: str | None = None,
      max_output_tokens: int | None = None,
      effort: str | None = "default",
      timeout_sec: float = 1800,
      base_url: str | None = None,
      api_key: str | None = None,
      sdk_retries: int = 5,
  ):
    import openai  # imported here so tests without the SDK can still import us

    self._openai = openai
    self.model = model or os.environ["MODEL_NAME"]
    self.max_output_tokens = max_output_tokens or int(
        os.environ.get("MAX_OUTPUT_TOKENS", "32000")
    )
    self.effort = default_effort(self.model) if effort == "default" else effort
    # The SDK reads OPENAI_BASE_URL / OPENAI_API_KEY set by the evaluator.
    # Non-streaming calls can take >15 min at max effort, so the timeout matches
    # the egress proxy's 30-minute idle limit.
    # base_url / api_key are for tests only; in evaluation both come from the env.
    self.client = openai.AsyncOpenAI(max_retries=sdk_retries, timeout=timeout_sec,
                                     base_url=base_url, api_key=api_key)

  async def chat(
      self,
      bridge: Any,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]] | None = None,
      tool_choice: str = "auto",
      timeout_sec: float | None = None,
  ) -> Reply:
    """Sends one chat request, retrying transient failures.

    Raises:
      ContextFull: the history must be shortened before calling again.
      ModelError: a non-retryable error, or retries are used up.
      asyncio.TimeoutError: `timeout_sec` passed (e.g. the wrap-up started).
    """
    kwargs: dict[str, Any] = {
        "model": self.model,
        "messages": mark_cache(self.model, messages),
        "max_completion_tokens": self.max_output_tokens,
    }
    if tools:
      kwargs["tools"] = tools
      kwargs["tool_choice"] = tool_choice
    if self.effort:
      kwargs["reasoning_effort"] = self.effort
    waits = iter(RETRY_WAITS)
    while True:
      try:
        reply = await asyncio.wait_for(
            self.client.chat.completions.create(**kwargs), timeout_sec
        )
        break
      except self._openai.APIError as exc:
        status = getattr(exc, "status_code", None)
        if status == 400 and CONTEXT_FULL.search(str(exc)):
          raise ContextFull(str(exc)) from exc
        wait = next(waits, None)
        retryable = status is None or status in (408, 409, 429) or status >= 500
        if wait is None or not retryable:
          raise ModelError(f"{status}: {str(exc)[:500]}") from exc
        left = bridge.time_left()
        if left is not None:
          wait = max(1, min(wait, left - 300))
        await bridge.log(f"model call failed ({str(exc)[:200]}); retry in {wait:.0f} s")
        await asyncio.sleep(wait)
    return await self._normalise(bridge, reply)

  async def _normalise(self, bridge: Any, reply: Any) -> Reply:
    usage: dict[str, int] = {}
    if reply.usage:
      details = getattr(reply.usage, "prompt_tokens_details", None)
      usage = {
          "input": reply.usage.prompt_tokens or 0,
          "output": reply.usage.completion_tokens or 0,
          "cache_read": getattr(details, "cached_tokens", 0) or 0,
      }
      await bridge.usage(self.model, usage["input"], usage["output"], usage["cache_read"])
    choice = reply.choices[0]
    # Send the turn back exactly as the endpoint returned it: Gemini refuses a
    # tool call that comes back without its thought signature.
    turn = choice.message.model_dump(exclude_none=True)
    return Reply(
        message=turn,
        text=choice.message.content or "",
        tool_calls=turn.get("tool_calls") or [],
        finish_reason=choice.finish_reason,
        usage=usage,
    )


def make_model() -> Any:
  """Returns the model the harness should use.

  `PLE_SCRIPTED_MODEL=1` gives the offline scripted model (local dry runs and
  tests only; it never runs in evaluation, where this variable is not set).
  """
  if os.environ.get("PLE_SCRIPTED_MODEL") == "1":
    from ple_core.testing import ScriptedModel

    return ScriptedModel()
  return ModelClient()
