"""Evaluation runner for Team A (owner: P5).

Provides the agreed shared interface:
    run_eval(tasks) -> scores, failure_labels

Supports:
  1. Executing task dictionaries locally through Team A's `harness.solve(session)`
     using `ple_core.bridge.LocalBridge` (with scripted/mock or configured model).
  2. Evaluating pre-recorded task entries from `eval/run.py` `results.json`.
  3. Custom task execution callables (e.g., `task["runner"]` or `executor` arg)
     for isolated unit testing and component benchmarking.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
import dataclasses
import importlib.util
import json
import os
import pathlib
import shutil
import sys
import tempfile
import time
import traceback
from typing import Any

from eval_tools.classifier import FailureClassification, classify_failure, summarize_failures
from eval_tools.logging_utils import EvalLogger, new_run_id
from eval_tools.scoring import ScoreBreakdown, ScoreConfig, aggregate_scores, score_task_result

EVAL_TOOLS_DIR = pathlib.Path(__file__).resolve().parent
PLE_CORE_DIR = EVAL_TOOLS_DIR.parent
REPO_ROOT = PLE_CORE_DIR.parent
TEAM_A_DIR = REPO_ROOT / "ple-team-a"

# Ensure ple_core is importable when invoked from repo root or eval_tools/.
if str(PLE_CORE_DIR) not in sys.path:
  sys.path.insert(0, str(PLE_CORE_DIR))

from ple_core import readers, verify  # noqa: E402
from ple_core.bridge import LocalBridge  # noqa: E402


@dataclasses.dataclass
class EvalRunResult:
  """Detailed output from `run_eval_detailed`."""

  run_id: str
  team: str
  scores: dict[str, float]
  failure_labels: dict[str, dict[str, Any]]
  breakdowns: dict[str, ScoreBreakdown]
  classifications: list[FailureClassification]
  executions: list[dict[str, Any]]
  summary: dict[str, Any]
  log_path: pathlib.Path


def _load_team_solve(harness_dir: pathlib.Path | None = None) -> Callable[[Any], Any]:
  """Loads `solve(session)` from Team A's `harness.py` by default."""
  target_dir = (harness_dir or TEAM_A_DIR).resolve()
  harness_file = target_dir / "harness.py"
  if not harness_file.is_file():
    raise FileNotFoundError(f"Team harness not found at {harness_file}")

  # Ensure Team A's local ple_core (or ple-core) is on sys.path.
  if str(target_dir) not in sys.path:
    sys.path.insert(0, str(target_dir))

  spec = importlib.util.spec_from_file_location(f"team_harness_{target_dir.name}", harness_file)
  if spec is None or spec.loader is None:
    raise ImportError(f"Could not load module spec from {harness_file}")
  mod = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(mod)
  if not callable(getattr(mod, "solve", None)):
    raise AttributeError(f"{harness_file} does not define async def solve(session)")
  return mod.solve


def _check_deliverables(
    bridge: LocalBridge,
    deliverables: list[str],
    final_message: str,
) -> tuple[list[str], list[str], list[str], dict[str, str]]:
  """Inspects created deliverables on disk and runs P8's verify checklist."""
  created: list[str] = []
  valid: list[str] = []
  contents: dict[str, str] = {}

  for rel in deliverables:
    try:
      local_path = bridge.local(rel)
    except Exception:
      continue
    if local_path.is_file() and local_path.stat().st_size > 0:
      created.append(rel)
      ext = local_path.suffix.lower()
      try:
        raw = local_path.read_bytes()
        if ext in (".docx", ".xlsx", ".xlsm", ".pdf", ".csv"):
          doc = readers.parse_bytes(rel, raw)
          if doc.kind != "binary":
            valid.append(rel)
          contents[rel] = doc.text
        else:
          valid.append(rel)
          contents[rel] = raw.decode("utf-8", "replace")
      except Exception:
        pass

  # Run P8 verify if deliverables were specified.
  issue_strs: list[str] = []
  if deliverables:
    checklist = verify.extract_checklist(bridge.instruction)
    for d in deliverables:
      if d not in checklist.deliverables:
        checklist.deliverables.append(d)
    try:
      issues = asyncio.run(verify.verify(bridge, checklist, final_message))
      issue_strs = [str(i) for i in issues]
    except Exception as exc:
      issue_strs = [f"[error] verify: {type(exc).__name__}: {exc}"]

  return created, valid, issue_strs, contents


def _execute_local_task(
    task: Mapping[str, Any],
    solve_fn: Callable[[Any], Any],
    *,
    scripted_model: bool = False,
) -> dict[str, Any]:
  """Runs one task dict locally via `LocalBridge` and `solve_fn`."""
  task_id = str(task.get("id") or "unknown")
  instruction = str(task.get("instruction") or "").strip()
  if not instruction:
    return {
        "id": task_id,
        "status": "error",
        "error": "Task is missing a non-empty 'instruction'.",
        "error_type": "InvalidTaskInput",
        "seconds": 0.0,
    }

  workdir = str(task.get("workdir") or "/app")
  timeout_sec = task.get("timeout_sec")
  deliverables = list(task.get("deliverables") or [])

  prev_scripted = os.environ.get("PLE_SCRIPTED_MODEL")
  if scripted_model:
    os.environ["PLE_SCRIPTED_MODEL"] = "1"

  t0 = time.monotonic()
  tmp_root = pathlib.Path(tempfile.mkdtemp(prefix=f"ple-eval-{task_id[:20]}-"))
  try:
    app_dir = task.get("app_dir")
    if app_dir and pathlib.Path(app_dir).is_dir():
      shutil.copytree(app_dir, tmp_root / workdir.lstrip("/"), dirs_exist_ok=True)

    input_files = task.get("files")
    if isinstance(input_files, Mapping):
      for rel_path, content in input_files.items():
        dest = (tmp_root / workdir.lstrip("/") / str(rel_path).lstrip("/")).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
          dest.write_bytes(content)
        else:
          dest.write_text(str(content), encoding="utf-8")

    bridge = LocalBridge(
        tmp_root,
        instruction=instruction,
        workdir=workdir,
        timeout_sec=float(timeout_sec) if timeout_sec is not None else 3600.0,
        verbose=False,
    )
    final_message = asyncio.run(solve_fn(bridge))
    elapsed = time.monotonic() - t0

    created, valid, issues, contents = _check_deliverables(bridge, deliverables, str(final_message or ""))
    return {
        "id": task_id,
        "status": "done",
        "final_message": str(final_message or ""),
        "seconds": round(elapsed, 4),
        "tokens": dict(bridge.tokens),
        "logs": list(bridge.logs),
        "deliverables_created": created,
        "deliverables_valid": valid,
        "deliverable_contents": contents,
        "verify_issues": issues,
    }
  except Exception as exc:
    elapsed = time.monotonic() - t0
    return {
        "id": task_id,
        "status": "error",
        "error": str(exc),
        "error_type": type(exc).__name__,
        "traceback": traceback.format_exc(),
        "seconds": round(elapsed, 4),
    }
  finally:
    if scripted_model:
      if prev_scripted is None:
        os.environ.pop("PLE_SCRIPTED_MODEL", None)
      else:
        os.environ["PLE_SCRIPTED_MODEL"] = prev_scripted
    shutil.rmtree(tmp_root, ignore_errors=True)


def _normalize_tasks(tasks: Any) -> list[Any]:
  """Normalizes `tasks` input (iterable, results.json path, or invalid input)."""
  if tasks is None:
    return []
  if isinstance(tasks, (str, os.PathLike)):
    p = pathlib.Path(tasks)
    if p.is_dir():
      p = p / "results.json"
    if p.is_file():
      data = json.loads(p.read_text(encoding="utf-8"))
      return list(data.get("tasks", []))
    return [{"id": str(tasks)}]
  if isinstance(tasks, Mapping):
    if "tasks" in tasks and isinstance(tasks["tasks"], list):
      return list(tasks["tasks"])
    return [tasks]
  if isinstance(tasks, Iterable):
    return list(tasks)
  return []


def run_eval_detailed(
    tasks: Any,
    *,
    executor: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
    harness_dir: pathlib.Path | None = None,
    score_config: ScoreConfig | None = None,
    log_dir: pathlib.Path | str | None = None,
    run_id: str | None = None,
    scripted_model: bool = False,
    team: str = "team-a",
) -> EvalRunResult:
  """Runs evaluation on `tasks`, logs structured JSONL, and returns full results."""
  logger = EvalLogger(run_id=run_id or new_run_id(f"{team}-eval"), log_dir=log_dir)
  raw_tasks = _normalize_tasks(tasks)

  scores: dict[str, float] = {}
  failure_labels: dict[str, dict[str, Any]] = {}
  breakdowns: dict[str, ScoreBreakdown] = {}
  classifications: list[FailureClassification] = []
  executions: list[dict[str, Any]] = []

  solve_fn: Callable[[Any], Any] | None = None

  for idx, raw in enumerate(raw_tasks):
    if isinstance(raw, str):
      task: dict[str, Any] = {"id": raw}
    elif isinstance(raw, Mapping):
      task = dict(raw)
    else:
      bad_id = f"invalid_task_{idx}"
      exec_rec = {
          "id": bad_id,
          "status": "error",
          "error": f"Invalid task entry of type {type(raw).__name__}",
          "error_type": "InvalidTaskInput",
          "seconds": 0.0,
      }
      bd = score_task_result({"id": bad_id}, exec_rec, score_config)
      fc = classify_failure({"id": bad_id}, exec_rec, bd.score, team=team)
      scores[bad_id] = bd.score
      breakdowns[bad_id] = bd
      executions.append(exec_rec)
      if fc:
        classifications.append(fc)
        failure_labels[bad_id] = fc.to_dict()
      logger.log_task(
          task_id=bad_id,
          status="error",
          score=bd.score,
          duration_sec=0.0,
          failure_label=fc.label if fc else None,
          responsible_component=fc.responsible_component if fc else None,
          error_details={"type": exec_rec["error_type"], "message": exec_rec["error"]},
      )
      continue

    task_id = str(task.get("id") or f"task_{idx}")
    task["id"] = task_id

    try:
      # Case 1: Pre-recorded eval/run.py result entry.
      if "measured" in task or ("score" in task and "instruction" not in task and "runner" not in task):
        exec_rec = dict(task)
      # Case 2: Task-level custom runner callable.
      elif callable(task.get("runner")):
        t0 = time.monotonic()
        res = task["runner"](task)
        exec_rec = dict(res) if isinstance(res, Mapping) else {"final_message": str(res)}
        exec_rec.setdefault("id", task_id)
        exec_rec.setdefault("status", "done")
        exec_rec.setdefault("seconds", round(time.monotonic() - t0, 4))
      # Case 3: Injected batch executor (used in tests or custom integrations).
      elif executor is not None:
        t0 = time.monotonic()
        res = executor(task)
        exec_rec = dict(res) if isinstance(res, Mapping) else {"final_message": str(res)}
        exec_rec.setdefault("id", task_id)
        exec_rec.setdefault("status", "done")
        exec_rec.setdefault("seconds", round(time.monotonic() - t0, 4))
      # Case 4: Default Team A harness execution over LocalBridge.
      else:
        if solve_fn is None:
          solve_fn = _load_team_solve(harness_dir)
        exec_rec = _execute_local_task(task, solve_fn, scripted_model=scripted_model)
    except Exception as exc:
      exec_rec = {
          "id": task_id,
          "status": "error",
          "error": str(exc),
          "error_type": type(exc).__name__,
          "traceback": traceback.format_exc(),
          "seconds": 0.0,
      }

    bd = score_task_result(task, exec_rec, score_config)
    fc = classify_failure(task, exec_rec, bd.score, team=team)

    scores[task_id] = bd.score
    breakdowns[task_id] = bd
    executions.append(exec_rec)

    if fc is not None:
      classifications.append(fc)
      failure_labels[task_id] = {
          "label": fc.label,
          "component": fc.responsible_component,
          "error_type": fc.error_type,
          "explanation": fc.explanation,
          "evidence": fc.evidence,
      }

    error_details = None
    if exec_rec.get("error"):
      error_details = {
          "type": exec_rec.get("error_type", "Error"),
          "message": str(exec_rec.get("error"))[:500],
      }

    logger.log_task(
        task_id=task_id,
        status=str(exec_rec.get("status") or "done"),
        score=bd.score,
        duration_sec=exec_rec.get("seconds"),
        failure_label=fc.label if fc else None,
        responsible_component=fc.responsible_component if fc else None,
        error_details=error_details,
        extra={
            "score_source": bd.source,
            "dimensions": bd.dimensions,
        },
    )

  score_stats = aggregate_scores(list(breakdowns.values()))
  failure_stats = summarize_failures(classifications)
  summary = {
      "team": team,
      "tasks_evaluated": len(scores),
      "score_stats": score_stats,
      "failure_stats": failure_stats,
  }
  logger.log_summary(summary)

  return EvalRunResult(
      run_id=logger.run_id,
      team=team,
      scores=scores,
      failure_labels=failure_labels,
      breakdowns=breakdowns,
      classifications=classifications,
      executions=executions,
      summary=summary,
      log_path=logger.log_path,
  )


def run_eval(tasks: Any) -> tuple[dict[str, float], dict[str, dict[str, Any]]]:
  """Agreed P5 contract: evaluates `tasks` and returns `(scores, failure_labels)`.

  Args:
    tasks: Iterable of task dicts/IDs, a `results.json` path, or a single task.

  Returns:
    Tuple `(scores, failure_labels)` where `scores` maps `task_id -> float`
    in `[0.0, 1.0]` and `failure_labels` maps failed/sub-1.0 `task_id` to its
    classification dictionary (`label`, `component`, `error_type`, `explanation`,
    `evidence`).
  """
  result = run_eval_detailed(tasks)
  return result.scores, result.failure_labels
