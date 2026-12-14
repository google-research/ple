"""The task-container bridge (owner: P1).

In a real run the bridge is a `taskbridge.Session`: the official kit's
implementation of the serve protocol (docs/protocol.md). Every other part only
uses the methods listed in `Bridge` below, so they never depend on WebSocket
details.

`LocalBridge` gives the same methods on a folder of your own machine, so parts
can be developed and tested without Docker, the evaluator or a model key.
"""

from __future__ import annotations

import asyncio
import os
import pathlib
import time
from typing import Any, Protocol

from ple_core import taskbridge

TaskError = taskbridge.TaskError
Cancelled = taskbridge.Cancelled


class Bridge(Protocol):
  """What every part may use to act inside the task container."""

  instruction: str
  workdir: str
  limits: dict[str, Any]
  mcp_servers: list[dict[str, Any]]
  final_message: str

  def time_left(self) -> float | None: ...

  async def exec(self, command: str, timeout_sec: int = 120) -> dict[str, Any]: ...

  async def read_file(self, path: str) -> bytes: ...

  async def write_file(
      self, path: str, data: bytes | str, append: bool = False
  ) -> int: ...

  async def http(
      self,
      url: str,
      method: str = "POST",
      headers: dict[str, str] | None = None,
      body: bytes = b"",
      timeout_sec: int = 120,
  ) -> dict[str, Any]: ...

  async def log(self, text: str) -> None: ...

  async def usage(
      self,
      model: str,
      input_tokens: int = 0,
      output_tokens: int = 0,
      cache_read_tokens: int = 0,
  ) -> None: ...


class LocalBridge:
  """A `Bridge` on a local folder, for development and tests.

  Container paths are mapped under `root`: `/app/x.pdf` becomes
  `<root>/app/x.pdf`. Commands run with bash in the mapped `workdir`, each in
  a fresh subshell like the real evaluator. There are no MCP servers.
  """

  def __init__(
      self,
      root: str | os.PathLike[str],
      instruction: str,
      workdir: str = "/app",
      timeout_sec: float | None = 3600,
      verbose: bool = True,
  ):
    self.root = pathlib.Path(root).resolve()
    self.instruction = instruction
    self.workdir = workdir
    self.limits = {"agent_timeout_sec": timeout_sec, "exec_timeout_sec": 600}
    self.mcp_servers: list[dict[str, Any]] = []
    self.final_message = ""
    self.deadline = time.monotonic() + timeout_sec if timeout_sec else None
    self.verbose = verbose
    self.logs: list[str] = []
    self.tokens = {"input": 0, "output": 0, "cache_read": 0, "calls": 0}
    self.local(workdir).mkdir(parents=True, exist_ok=True)

  def local(self, path: str) -> pathlib.Path:
    """Maps a container path (absolute or relative to workdir) to the disk."""
    p = path if path.startswith("/") else f"{self.workdir.rstrip('/')}/{path}"
    out = (self.root / p.lstrip("/")).resolve()
    if out != self.root and self.root not in out.parents:
      raise TaskError(f"{path} is outside the task folder")
    return out

  def time_left(self) -> float | None:
    return None if self.deadline is None else self.deadline - time.monotonic()

  async def exec(self, command: str, timeout_sec: int = 120) -> dict[str, Any]:
    proc = await asyncio.create_subprocess_exec(
        "bash",
        "-c",
        command,
        cwd=self.local(self.workdir),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
      out, _ = await asyncio.wait_for(proc.communicate(), timeout_sec)
      timed_out, code = False, proc.returncode
    except asyncio.TimeoutError:
      proc.kill()
      out, _ = await proc.communicate()
      timed_out, code = True, 124
    text = out.decode("utf-8", "replace")
    truncated = len(text) > 100_000
    if truncated:
      text = text[:50_000] + "\n...\n" + text[-50_000:]
    return {
        "exit_code": code,
        "output": text,
        "truncated": truncated,
        "timed_out": timed_out,
    }

  async def read_file(self, path: str) -> bytes:
    p = self.local(path)
    if not p.is_file():
      raise TaskError(f"read_file: {path}: no such file")
    return p.read_bytes()[:10_000_000]

  async def write_file(
      self, path: str, data: bytes | str, append: bool = False
  ) -> int:
    p = self.local(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    raw = data.encode() if isinstance(data, str) else data
    with open(p, "ab" if append else "wb") as f:
      f.write(raw)
    return p.stat().st_size

  async def http(self, url: str, method: str = "POST", headers=None,
                 body: bytes = b"", timeout_sec: int = 120) -> dict[str, Any]:
    raise TaskError("LocalBridge has no MCP servers")

  async def log(self, text: str) -> None:
    self.logs.append(text)
    if self.verbose:
      print(f"  [log] {text[:300]}")

  async def usage(self, model: str, input_tokens: int = 0,
                  output_tokens: int = 0, cache_read_tokens: int = 0) -> None:
    self.tokens["input"] += input_tokens
    self.tokens["output"] += output_tokens
    self.tokens["cache_read"] += cache_read_tokens
    self.tokens["calls"] += 1
