"""Run a harness end to end on the toy task, with no Docker and (by default) no model.

    python examples/dry_run.py                     # template harness + scripted model, free
    python examples/dry_run.py --repo ../ple-team-a
    python examples/dry_run.py --repo ../ple-team-a --live   # real model from your env

--live uses whatever OpenAI-compatible model your environment points at, for
example a free Google AI Studio key:
    export OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
    export OPENAI_API_KEY=<your AI Studio key>   MODEL_NAME=<a gemini model id>
Never commit keys; keep them in a *.env file outside the repo.

It starts the harness's real serve.py on a free port, connects the fake
evaluator over the real WebSocket protocol, and checks the deliverable.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import time

CORE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CORE))
sys.path.insert(0, str(CORE / "examples"))

from fake_evaluator import run_task  # noqa: E402

TOY = CORE / "examples" / "toy_task"


def free_port() -> int:
  with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    return s.getsockname()[1]


def harness_dir(repo: str | None) -> pathlib.Path:
  if repo:
    return pathlib.Path(repo).resolve()
  # The template has no ple_core/ of its own: run it against this core.
  return CORE / "template"


async def main_async(args) -> int:
  hdir = harness_dir(args.repo)
  run_root = CORE / "examples" / "toy_task" / "run"
  if run_root.exists():
    shutil.rmtree(run_root)
  shutil.copytree(TOY / "app", run_root / "app")
  instruction = (TOY / "instruction.md").read_text()

  port = free_port()
  env = dict(os.environ, PORT=str(port), PYTHONPATH=f"{hdir}{os.pathsep}{CORE}")
  if not args.live:
    env.update(PLE_SCRIPTED_MODEL="1", MODEL_NAME="scripted")
  proc = subprocess.Popen([sys.executable, str(hdir / "serve.py")], env=env, cwd=hdir)
  try:
    time.sleep(0.5)
    if proc.poll() is not None:
      print("serve.py exited at start")
      return 1
    print(f"harness: {hdir}  model: {'live ' + os.environ.get('MODEL_NAME', '?') if args.live else 'scripted'}")
    result = await run_task(f"ws://127.0.0.1:{port}", str(run_root), instruction,
                            timeout_sec=args.timeout)
  finally:
    proc.terminate()
    proc.wait(10)

  report = run_root / "app" / "output" / "report.docx"
  tokens = sum(u.get("input_tokens", 0) + u.get("output_tokens", 0) for u in result["usage"])
  print("\n=== result ===")
  print(f"ended by: {result['ended_by']}   requests: {result['requests']}   "
        f"model calls: {len(result['usage'])}   tokens: {tokens}")
  print(f"final message:\n{result['final_message']}\n")
  ok = result["ended_by"] == "done" and report.is_file() and report.stat().st_size > 0
  print(f"deliverable {report.relative_to(CORE)}: {'OK' if report.is_file() else 'MISSING'}")
  print("DRY RUN PASSED" if ok else "DRY RUN FAILED")
  return 0 if ok else 1


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--repo", help="team repo to run (default: template + this core)")
  ap.add_argument("--live", action="store_true", help="use the real model from your environment")
  ap.add_argument("--timeout", type=int, default=1800)
  sys.exit(asyncio.run(main_async(ap.parse_args())))


if __name__ == "__main__":
  main()
