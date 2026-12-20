"""Evidence-based failure classification and component attribution (owner: P5).

Classifies tasks scoring below 1.0 (or failing execution) using consistent
failure labels and associates a responsible component (P1-P10) ONLY when
supported by execution evidence or explicit ownership metadata.
"""

from __future__ import annotations

import csv
import dataclasses
import pathlib
import re
from typing import Any, Mapping, Sequence

COMPONENT_NAMES: dict[str, str] = {
    "P1": "P1 Platform",
    "P2": "P2 Strategy (Team B)",
    "P3": "P3 Document Readers",
    "P4": "P4 Playbooks",
    "P5": "P5 Eval Tooling",
    "P6": "P6 Context & Budget",
    "P7": "P7 Engineering Tools",
    "P8": "P8 Verifier",
    "P9": "P9 Deliverable Writer",
    "P10": "P10 Strategy (Team A)",
    "Unknown": "Unknown",
}

FAILURE_LABELS = (
    "missing deliverable",
    "wrong format",
    "wrong number",
    "wrong method/code clause",
    "misread input",
    "ran out of time",
    "context overflow",
    "model error",
    "tool error",
    "harness error",
    "evaluator fault",
    "unknown",
)


@dataclasses.dataclass
class FailureClassification:
  """Structured failure record for a single task."""

  task_id: str
  label: str
  responsible_component: str  # "P1".."P10" or "Unknown"
  error_type: str
  explanation: str
  evidence: list[str] = dataclasses.field(default_factory=list)

  def to_dict(self) -> dict[str, Any]:
    return dataclasses.asdict(self)


def _normalize_component(raw: Any) -> str | None:
  if not raw:
    return None
  text = str(raw).strip()
  m = re.match(r"^(P(?:10|[1-9]))\b", text, re.IGNORECASE)
  if m:
    return m.group(1).upper()
  return None


def _component_from_traceback(trace: str, team: str = "team-a") -> str | None:
  """Extracts component ownership from module paths in a traceback."""
  if not trace:
    return None
  # Order from most specific submodules to core modules.
  patterns: list[tuple[str, str]] = [
      (r"ple_core[/\\]readers[/\\]", "P3"),
      (r"ple_core[/\\]playbooks[/\\]", "P4"),
      (r"eval_tools[/\\]", "P5"),
      (r"ple_core[/\\]context\.py", "P6"),
      (r"ple_core[/\\]tools[/\\]", "P7"),
      (r"ple_core[/\\]verify[/\\]", "P8"),
      (r"ple_core[/\\]writers[/\\]", "P9"),
      (r"ple_core[/\\](?:bridge|model_client|taskbridge|types)\.py", "P1"),
      (r"ple_core[/\\]loop\.py", "P10" if team == "team-a" else "P2"),
      (r"ple-team-a[/\\]harness\.py", "P10"),
      (r"ple-team-b[/\\]harness\.py", "P2"),
  ]
  # Check deepest frames first (bottom of traceback).
  lines = trace.splitlines()
  for line in reversed(lines):
    for pat, comp in patterns:
      if re.search(pat, line):
        return comp
  return None


def classify_failure(
    task: Mapping[str, Any],
    execution: Mapping[str, Any],
    score: float,
    *,
    team: str = "team-a",
) -> FailureClassification | None:
  """Classifies a task failure or sub-1.0 score from execution evidence.

  Returns `None` when `score >= 1.0` and no execution error occurred.
  """
  task_id = str(task.get("id") or execution.get("id") or "unknown")
  error_msg = str(execution.get("error") or "").strip()
  error_type = str(execution.get("error_type") or "").strip()
  traceback_str = str(execution.get("traceback") or "").strip()
  status = str(execution.get("status") or "").lower()
  kind = str(execution.get("kind") or "").lower()
  issues = execution.get("verify_issues") or []
  logs = "\n".join(str(x) for x in (execution.get("logs") or []))
  combined = f"{error_type} {error_msg} {status} {kind} {logs}".lower()

  if score >= 1.0 and not error_msg and status not in ("error", "failed", "timeout", "cancelled"):
    return None

  evidence: list[str] = []
  explicit_comp = _normalize_component(
      execution.get("responsible_component") or task.get("owner") or task.get("component")
  )
  tb_comp = _component_from_traceback(traceback_str, team=team)

  # 1. Explicit evaluator / Harbor faults (not agent's fault unless stated).
  if kind in ("no trial", "harbor failed", "grader failed", "task error") or (
      "harbor" in combined and "failed" in combined
  ):
    comp = explicit_comp or "Unknown"
    evidence.append(f"evaluator kind={kind or status}")
    return FailureClassification(
        task_id=task_id,
        label="evaluator fault",
        responsible_component=comp,
        error_type=error_type or "EvaluatorFault",
        explanation=f"Evaluator/container fault prevented measurement ({kind or status}).",
        evidence=evidence,
    )

  # 2. Context overflow.
  if any(k in combined for k in ("contextfull", "context_length_exceeded", "context window", "prompt is too long", "maximum context length")):
    comp = explicit_comp or tb_comp or "P6"
    evidence.append("context overflow pattern matched in error/logs")
    return FailureClassification(
        task_id=task_id,
        label="context overflow",
        responsible_component=comp,
        error_type=error_type or "ContextFull",
        explanation="Conversation exceeded the model's context window.",
        evidence=evidence,
    )

  # 3. Timeout / ran out of time.
  if any(k in combined for k in ("timeout", "timed out", "time is up", "agenttimeouterror", "cancelled")):
    comp = explicit_comp or ("P6" if "budget" in combined else ("P10" if team == "team-a" else "P2"))
    evidence.append(f"timeout/cancel indicator in status={status or kind}")
    return FailureClassification(
        task_id=task_id,
        label="ran out of time",
        responsible_component=comp,
        error_type=error_type or "Timeout",
        explanation="Task execution ran out of time before completing all deliverables.",
        evidence=evidence,
    )

  # 4. Model / API errors.
  if any(k in combined for k in ("modelerror", "rate limit", "429", "400:", "503", "apierror", "openai")):
    comp = explicit_comp or tb_comp or "P1"
    evidence.append(f"model/API error indicator: {error_msg[:160] or status}")
    return FailureClassification(
        task_id=task_id,
        label="model error",
        responsible_component=comp,
        error_type=error_type or "ModelError",
        explanation=error_msg[:240] or "Model client call failed.",
        evidence=evidence,
    )

  # 5. Missing or invalid deliverables (from verify issues or missing expected files).
  expected_delivs = list(task.get("deliverables") or execution.get("expected_deliverables") or [])
  created_delivs = list(execution.get("deliverables_created") or [])
  valid_delivs = list(execution.get("deliverables_valid") or [])

  missing_files = [d for d in expected_delivs if d not in created_delivs]
  invalid_files = [d for d in created_delivs if d not in valid_delivs and expected_delivs]

  issue_texts = " ".join(str(i) for i in issues).lower()
  if missing_files or "does not exist" in issue_texts or "is empty" in issue_texts:
    comp = explicit_comp or tb_comp or "P8"
    if missing_files:
      evidence.append(f"missing deliverables: {missing_files}")
    if issues:
      evidence.append(f"verify issues: {len(issues)}")
    return FailureClassification(
        task_id=task_id,
        label="missing deliverable",
        responsible_component=comp,
        error_type=error_type or "MissingDeliverable",
        explanation=f"Expected deliverable(s) missing or empty: {', '.join(missing_files) or 'see verify issues'}.",
        evidence=evidence,
    )

  if invalid_files or "does not open" in issue_texts or "wrong format" in combined:
    comp = explicit_comp or tb_comp or "P9"
    evidence.append(f"invalid/corrupt deliverables: {invalid_files or 'verify format issue'}")
    return FailureClassification(
        task_id=task_id,
        label="wrong format",
        responsible_component=comp,
        error_type=error_type or "InvalidFormat",
        explanation="Deliverable could not be parsed or had invalid format.",
        evidence=evidence,
    )

  # 6. Tool / Reader / Harness exceptions.
  if "tool " in combined and "failed" in combined or "taskerror" in combined:
    comp = explicit_comp or tb_comp or "P7"
    evidence.append(f"tool failure in logs/error: {error_msg[:160]}")
    return FailureClassification(
        task_id=task_id,
        label="tool error",
        responsible_component=comp,
        error_type=error_type or "ToolError",
        explanation=error_msg[:240] or "Tool execution failed inside task container.",
        evidence=evidence,
    )

  if error_msg or error_type:
    comp = explicit_comp or tb_comp or "Unknown"
    evidence.append(f"exception {error_type or 'Error'}: {error_msg[:160]}")
    return FailureClassification(
        task_id=task_id,
        label="harness error",
        responsible_component=comp,
        error_type=error_type or "HarnessError",
        explanation=error_msg[:240] or "Unhandled harness execution error.",
        evidence=evidence,
    )

  # 7. Partial / low score with clean execution (rubric/checks deduction).
  if "numeric" in combined or "wrong number" in combined or "mismatch" in combined:
    return FailureClassification(
        task_id=task_id,
        label="wrong number",
        responsible_component=explicit_comp or "Unknown",
        error_type="NumericMismatch",
        explanation=f"Task scored {score:.3f} (< 1.0) with numeric discrepancy.",
        evidence=[f"score={score:.3f}"],
    )

  return FailureClassification(
      task_id=task_id,
      label="unknown",
      responsible_component=explicit_comp or "Unknown",
      error_type="PartialScore" if score > 0 else "UnclassifiedFailure",
      explanation=f"Task scored {score:.3f} (< 1.0) without deterministic error attribution.",
      evidence=[f"score={score:.3f}", f"status={status or 'unknown'}"],
  )


def summarize_failures(classifications: Sequence[FailureClassification]) -> dict[str, Any]:
  """Summarizes failure counts by label and responsible component."""
  by_label: dict[str, int] = {}
  by_component: dict[str, int] = {}
  for c in classifications:
    by_label[c.label] = by_label.get(c.label, 0) + 1
    by_component[c.responsible_component] = by_component.get(c.responsible_component, 0) + 1
  return {
      "total_failures": len(classifications),
      "by_label": dict(sorted(by_label.items(), key=lambda kv: (-kv[1], kv[0]))),
      "by_component": dict(sorted(by_component.items(), key=lambda kv: (-kv[1], kv[0]))),
  }


def export_failure_labels_csv(
    classifications: Sequence[FailureClassification],
    out_path: pathlib.Path | str,
    run_name: str = "eval",
) -> pathlib.Path:
  """Writes classifications in the schema expected by `plots.py` (`failure_labels.csv`)."""
  path = pathlib.Path(out_path)
  path.parent.mkdir(parents=True, exist_ok=True)
  with path.open("w", newline="", encoding="utf-8") as fh:
    writer = csv.DictWriter(fh, fieldnames=["task", "run", "label", "part", "note"])
    writer.writeheader()
    for c in classifications:
      writer.writerow({
          "task": c.task_id,
          "run": run_name,
          "label": c.label,
          "part": COMPONENT_NAMES.get(c.responsible_component, c.responsible_component),
          "note": c.explanation,
      })
  return path
