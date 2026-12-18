"""Run the official `kit check` on a team folder (owner: P1).

    python ple-core/scripts/check_entry.py ple-team-a --mock          # free: mock model, no key
    python ple-core/scripts/check_entry.py ple-team-a --env-file ~/ple-local.env   # real model

Run it from the root of our `ple` repo (the fork of the official kit).

`kit check` wants the entry to be the root of its own git repository with
everything committed, but our team folders live inside this repo. So the
script copies the folder into a temporary repo, commits it there, and runs
`kit check` on that copy. Your working tree is never changed.

--mock switches the copy to the local mock model (examples/mock_openai.py),
which tests build, listen, smoke, MCP and cancel without any API key. It can
never say "ready to submit": only a google-cloud model can.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

CORE = pathlib.Path(__file__).resolve().parent.parent
KIT_ROOT = CORE.parent  # the fork of google-research/ple


def free_port() -> int:
  with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    return s.getsockname()[1]


def export(entry: pathlib.Path, dest: pathlib.Path, mock: bool, model_api: str | None = None) -> None:
  shutil.copytree(entry, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".venv", "runs"))
  y = dest / "submission.yaml"
  if mock:
    y.write_text(re.sub(r"(?m)^model_api:.*$", "model_api: openai-compatible/mock\n"
                        "model_base_url: https://llm.example.org/v1", y.read_text()))
  elif model_api:  # e.g. gemini/gemini-3.8-flash with your own AI Studio key (local runs only)
    y.write_text(re.sub(r"(?m)^model_api:.*$", f"model_api: {model_api}", y.read_text()))
  git = ["git", "-C", str(dest)]
  subprocess.run(git + ["init", "-q", "-b", "main"], check=True)
  subprocess.run(git + ["add", "-A"], check=True)
  subprocess.run(git + ["-c", "user.name=check", "-c", "user.email=check@localhost",
                        "commit", "-q", "-m", "check copy"], check=True)


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("entry", help="team folder, e.g. ple-team-a")
  ap.add_argument("--mock", action="store_true", help="use the local mock model (no key, no cost)")
  ap.add_argument("--env-file", help="MODEL_PROXY_URL / MODEL_PROXY_KEY or your own model's key")
  ap.add_argument("--model-api", help="override model_api in the copy, e.g. gemini/gemini-3.8-flash "
                  "(local runs only; the committed submission.yaml is untouched)")
  ap.add_argument("--eval", metavar="TASKS",
                  help="run these dev tasks with eval/run.py instead of kit check (comma-separated "
                  "ids, or 'all'); scores only: the entry's artifacts/ are never touched")
  ap.add_argument("--no-cancel-test", action="store_true")
  ap.add_argument("--keep-copy", action="store_true")
  a, rest = ap.parse_known_args()

  entry = pathlib.Path(a.entry).resolve()
  tmp = pathlib.Path(tempfile.mkdtemp(prefix="ple-check-"))
  copy = tmp / entry.name
  export(entry, copy, a.mock, a.model_api)
  if a.eval:
    # Scores go to runs/<name>-<time>/ in the repo root (git-ignored).
    cmd = ["uv", "run", "python", "eval/run.py", str(copy), "--no-export"]
    if a.eval != "all":
      cmd += ["--tasks", a.eval]
  else:
    cmd = ["uv", "run", "python", "-m", "kit", "check", str(copy)]
    if not a.no_cancel_test:
      cmd.append("--cancel-test")
  if a.env_file:
    cmd += ["--env-file", a.env_file]
  env = dict(os.environ)
  mock = None
  if a.mock:
    port = free_port()
    mock = subprocess.Popen([sys.executable, str(CORE / "examples/mock_openai.py"), "--port", str(port)])
    time.sleep(1)
    cmd += ["--model-base-url", f"http://localhost:{port}/v1"]
    env["MODEL_API_KEY"] = "mock-key"
  cmd += rest
  print("$ " + " ".join(cmd), flush=True)
  try:
    return subprocess.run(cmd, cwd=KIT_ROOT, env=env).returncode
  finally:
    if mock:
      mock.terminate()
    if a.keep_copy:
      print(f"copy kept at {copy}")
    else:
      shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
  sys.exit(main())
