"""The whole pipeline on the toy task, with the scripted model (no key, no cost)."""

import asyncio
import os
import shutil
import subprocess
import sys

from conftest import CORE


def test_solve_in_process(tmp_path, monkeypatch):
  monkeypatch.setenv("PLE_SCRIPTED_MODEL", "1")
  import harness
  from ple_core.bridge import LocalBridge

  shutil.copytree(CORE / "examples/toy_task/app", tmp_path / "app")
  b = LocalBridge(tmp_path, (CORE / "examples/toy_task/instruction.md").read_text(), verbose=False)
  final = asyncio.run(harness.solve(b))
  assert "report.docx" in final
  assert (tmp_path / "app/output/report.docx").stat().st_size > 0


def test_dry_run_over_websocket():
  r = subprocess.run([sys.executable, str(CORE / "examples/dry_run.py")], capture_output=True,
                     text=True, timeout=120, env=dict(os.environ))
  assert "DRY RUN PASSED" in r.stdout, r.stdout + r.stderr
