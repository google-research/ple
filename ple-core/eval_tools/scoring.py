"""Transparent, configurable scoring system for P5 evaluation (owner: P5).

Separates scoring logic from task execution (`runner.py`).

Official PLE benchmark scoring (`eval/run.py` + Harbor verifiers) grades each
task in `[0.0, 1.0]` as `reward / reward_scale` via programmatic `checks`,
LLM `rubric`, or `checks-judge`.

When running local/offline evaluations without the Harbor container graders
(e.g. `LocalBridge` dry runs or unit/nightly checks), this module provides a
documented, configurable heuristic rubric (`ScoreConfig`) over:
  1. Execution success (did the harness finish without crashing/timing out?)
  2. Task completion (was a non-empty final summary produced?)
  3. Deliverable existence & completeness (were expected deliverables created?)
  4. Output structure & validity (do deliverables open cleanly with P3 readers?)
  5. Output correctness (exact/numeric/substring/expected-output checks when
     expected outputs are provided; handled gracefully if missing/invalid).

If an official grader `score` (or `reward` + `reward_scale`) is already present
in the execution result, that authoritative score is preserved.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import dataclasses
import math
from typing import Any


@dataclasses.dataclass(frozen=True)
class ScoreConfig:
  """Configurable weights for local/provisional task scoring.

  Weights apply when no authoritative benchmark `score` is provided by
  `eval/run.py` / Harbor. They are normalized automatically if they do not sum
  to 1.0.
  """

  execution_success_weight: float = 0.20
  task_completion_weight: float = 0.15
  completeness_weight: float = 0.25
  validity_weight: float = 0.20
  correctness_weight: float = 0.20

  def normalized_weights(self) -> dict[str, float]:
    raw = {
        "execution_success": max(0.0, float(self.execution_success_weight)),
        "task_completion": max(0.0, float(self.task_completion_weight)),
        "completeness": max(0.0, float(self.completeness_weight)),
        "validity": max(0.0, float(self.validity_weight)),
        "correctness": max(0.0, float(self.correctness_weight)),
    }
    total = sum(raw.values())
    if total <= 0:
      return {k: 0.2 for k in raw}
    return {k: v / total for k, v in raw.items()}


@dataclasses.dataclass
class ScoreBreakdown:
  """Transparent per-dimension score breakdown for one task."""

  task_id: str
  score: float
  source: str  # "official_grader" | "rubric_heuristic" | "unmeasured"
  dimensions: dict[str, float]
  notes: list[str] = dataclasses.field(default_factory=list)


def _clamp01(value: Any) -> float | None:
  if isinstance(value, bool) or not isinstance(value, (int, float)):
    return None
  if not math.isfinite(value):
    return None
  return max(0.0, min(1.0, float(value)))


def _check_correctness(
    result: Mapping[str, Any],
    expected: Any,
    notes: list[str],
) -> float | None:
  """Evaluates output correctness against `expected` when provided.

  Returns None if no valid expected output specification is available so the
  caller can redistribute weight rather than penalizing missing ground truth.
  """
  if expected is None:
    return None

  final_text = str(result.get("final_message") or "")
  outputs = result.get("deliverable_contents") or {}

  if isinstance(expected, str):
    if not expected.strip():
      notes.append("expected output string is empty; correctness skipped")
      return None
    haystack = final_text + "\n" + "\n".join(str(v) for v in outputs.values())
    return 1.0 if expected.strip().lower() in haystack.lower() else 0.0

  if isinstance(expected, Mapping):
    checks_passed = 0
    checks_total = 0

    contains = expected.get("contains")
    if isinstance(contains, Sequence) and not isinstance(contains, (str, bytes)):
      haystack = (final_text + "\n" + "\n".join(str(v) for v in outputs.values())).lower()
      for needle in contains:
        if isinstance(needle, str) and needle.strip():
          checks_total += 1
          if needle.strip().lower() in haystack:
            checks_passed += 1

    numeric = expected.get("numeric")
    if isinstance(numeric, Mapping):
      actual_nums = result.get("extracted_numbers") or {}
      for key, spec in numeric.items():
        checks_total += 1
        target_val = spec.get("value") if isinstance(spec, Mapping) else spec
        tol = float(spec.get("rel_tol", 0.05)) if isinstance(spec, Mapping) else 0.05
        actual = actual_nums.get(key) if isinstance(actual_nums, Mapping) else None
        if isinstance(actual, (int, float)) and isinstance(target_val, (int, float)):
          if math.isclose(float(actual), float(target_val), rel_tol=tol, abs_tol=1e-6):
            checks_passed += 1

    exact = expected.get("exact_final")
    if isinstance(exact, str) and exact.strip():
      checks_total += 1
      if final_text.strip() == exact.strip():
        checks_passed += 1

    if checks_total == 0:
      notes.append("expected output mapping had no valid checks; correctness skipped")
      return None
    return checks_passed / checks_total

  notes.append(f"unsupported expected output type ({type(expected).__name__}); correctness skipped")
  return None


def score_task_result(
    task: Mapping[str, Any],
    execution: Mapping[str, Any],
    config: ScoreConfig | None = None,
) -> ScoreBreakdown:
  """Computes a transparent score in `[0.0, 1.0]` for a single task execution.

  Args:
    task: Task specification dict (e.g. `id`, `deliverables`, `expected`).
    execution: Execution record dict (from `eval/run.py` or `runner.py`).
    config: Optional `ScoreConfig` for heuristic scoring.

  Returns:
    A `ScoreBreakdown` with total score, source, per-dimension values, and notes.
  """
  cfg = config or ScoreConfig()
  task_id = str(task.get("id") or execution.get("id") or "unknown")
  notes: list[str] = []

  # 1. Authoritative score from official Harbor / eval/run.py results.
  if execution.get("measured") is True:
    official = _clamp01(execution.get("score"))
    if official is not None:
      return ScoreBreakdown(
          task_id=task_id,
          score=round(official, 6),
          source="official_grader",
          dimensions={"official_score": round(official, 6)},
          notes=["Used authoritative score from measured benchmark run."],
      )
    reward = execution.get("reward")
    scale = execution.get("reward_scale", 1.0)
    if (
        isinstance(reward, (int, float))
        and not isinstance(reward, bool)
        and isinstance(scale, (int, float))
        and not isinstance(scale, bool)
        and scale > 0
    ):
      computed = _clamp01(float(reward) / float(scale))
      if computed is not None:
        return ScoreBreakdown(
            task_id=task_id,
            score=round(computed, 6),
            source="official_grader",
            dimensions={"official_score": round(computed, 6)},
            notes=["Computed score from reward / reward_scale."],
        )

  # Unmeasured official run (e.g., Harbor/Docker/evaluator fault) -> 0.0
  if execution.get("measured") is False and "kind" in execution:
    notes.append(f"Task unmeasured (kind={execution.get('kind')}); assigned 0.0.")
    return ScoreBreakdown(
        task_id=task_id,
        score=0.0,
        source="unmeasured",
        dimensions={"execution_success": 0.0},
        notes=notes,
    )

  # 2. Local / heuristic scoring when no official grader score is available.
  status = str(execution.get("status") or "").lower()
  has_error = bool(execution.get("error")) or status in ("error", "failed", "timeout", "cancelled")
  exec_ok = 0.0 if has_error else 1.0

  final_msg = str(execution.get("final_message") or "").strip()
  completion = 1.0 if final_msg else 0.0

  expected_deliverables = list(task.get("deliverables") or execution.get("expected_deliverables") or [])
  created_deliverables = list(execution.get("deliverables_created") or [])
  valid_deliverables = list(execution.get("deliverables_valid") or [])

  if expected_deliverables:
    completeness = len(set(created_deliverables) & set(expected_deliverables)) / len(expected_deliverables)
    validity = len(set(valid_deliverables) & set(expected_deliverables)) / len(expected_deliverables)
  elif created_deliverables:
    completeness = 1.0
    validity = len(valid_deliverables) / len(created_deliverables)
  else:
    completeness = 1.0 if completion > 0 and not has_error else 0.0
    validity = completeness
    if completion > 0:
      notes.append("No explicit deliverables list; inferred completeness/validity from execution.")

  expected_out = task.get("expected") if "expected" in task else task.get("expected_output")
  correctness = _check_correctness(execution, expected_out, notes)

  dims: dict[str, float] = {
      "execution_success": exec_ok,
      "task_completion": completion,
      "completeness": completeness,
      "validity": validity,
  }
  weights = cfg.normalized_weights()

  if correctness is None:
    # Redistribute correctness weight proportionally across available dimensions.
    active_keys = ["execution_success", "task_completion", "completeness", "validity"]
    active_sum = sum(weights[k] for k in active_keys)
    score = sum(dims[k] * (weights[k] / active_sum) for k in active_keys) if active_sum > 0 else 0.0
  else:
    dims["correctness"] = correctness
    score = sum(dims[k] * weights[k] for k in dims)

  if has_error and score > 0.25:
    # Cap partial credit if execution itself crashed.
    score = min(score, 0.25)
    notes.append("Score capped at 0.25 due to execution failure.")

  return ScoreBreakdown(
      task_id=task_id,
      score=round(max(0.0, min(1.0, score)), 6),
      source="rubric_heuristic",
      dimensions={k: round(v, 4) for k, v in dims.items()},
      notes=notes,
  )


def aggregate_scores(breakdowns: Sequence[ScoreBreakdown] | Mapping[str, float]) -> dict[str, Any]:
  """Aggregates per-task scores into summary statistics."""
  if isinstance(breakdowns, Mapping):
    values = [float(v) for v in breakdowns.values()]
  else:
    values = [float(b.score) for b in breakdowns]

  if not values:
    return {
        "count": 0,
        "mean_score": 0.0,
        "min_score": 0.0,
        "max_score": 0.0,
        "pass_rate_1_0": 0.0,
        "pass_rate_0_5": 0.0,
    }

  n = len(values)
  return {
      "count": n,
      "mean_score": round(sum(values) / n, 6),
      "min_score": round(min(values), 6),
      "max_score": round(max(values), 6),
      "pass_rate_1_0": round(sum(1 for v in values if v >= 1.0) / n, 4),
      "pass_rate_0_5": round(sum(1 for v in values if v >= 0.5) / n, 4),
  }
