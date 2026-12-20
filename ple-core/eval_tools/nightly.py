"""Team A nightly 8-task evaluation runner and failure router (owner: P5).

Fixed 8-task subset from `eval/dev_set.yaml` covering all four engineering
disciplines (Structural, Civil, Electrical, Mechanical) and all three grading
modes (`checks`, `rubric`, `checks-judge`):
  - Structural: wind-diaphragm-shear (checks), eor-review-corrections (checks-judge)
  - Civil:      foundation-strategy (checks-judge), footing-settlement-verification (rubric)
  - Electrical: lv-cable-sizing (checks-judge), mv-conveyance-study (checks)
  - Mechanical: data-hall-mep-routing (checks), fire-test-validation-memo (rubric)

Usage:
  # Dry-run / mock mode (free, no Docker, no API key):
  python -m eval_tools.nightly --dry-run

  # Analyze an existing eval/run.py output directory for Team A:
  python -m eval_tools.nightly --results runs/ple-team-a-.../results.json --label nightly-dec20 --plots

  # Print comma-separated 8-task IDs for check_entry.py / eval/run.py:
  python -m eval_tools.nightly --print-tasks
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import pathlib
import re
import sys
from typing import Any

import yaml

from eval_tools.classifier import COMPONENT_NAMES, export_failure_labels_csv, summarize_failures
from eval_tools.logging_utils import new_run_id, utc_now_iso
from eval_tools.runner import EvalRunResult, run_eval_detailed

EVAL_TOOLS_DIR = pathlib.Path(__file__).resolve().parent
PLE_CORE_DIR = EVAL_TOOLS_DIR.parent
REPO_ROOT = PLE_CORE_DIR.parent
DEV_SET_YAML = REPO_ROOT / "eval" / "dev_set.yaml"
TEAM_A_DIR = REPO_ROOT / "ple-team-a"
DEFAULT_REPORTS_DIR = EVAL_TOOLS_DIR / "reports"

NIGHTLY_8_TASKS: tuple[str, ...] = (
    "wind-diaphragm-shear",
    "eor-review-corrections",
    "foundation-strategy",
    "footing-settlement-verification",
    "lv-cable-sizing",
    "mv-conveyance-study",
    "data-hall-mep-routing",
    "fire-test-validation-memo",
)


def load_dev_set_index(dev_set_path: pathlib.Path | None = None) -> dict[str, dict[str, Any]]:
  """Loads task metadata from `eval/dev_set.yaml` keyed by task ID."""
  path = dev_set_path or DEV_SET_YAML
  if not path.is_file():
    return {}
  data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
  return {str(t["id"]): dict(t) for t in data.get("tasks", []) if isinstance(t, dict) and t.get("id")}


def select_nightly_tasks(
    task_ids: tuple[str, ...] | list[str] = NIGHTLY_8_TASKS,
    dev_set_path: pathlib.Path | None = None,
) -> list[dict[str, Any]]:
  """Returns task descriptors for the fixed 8-task nightly subset."""
  index = load_dev_set_index(dev_set_path)
  selected: list[dict[str, Any]] = []
  for tid in task_ids:
    meta = dict(index.get(tid) or {"id": tid})
    meta.setdefault("id", tid)
    if "instruction" not in meta:
      title = meta.get("title") or tid
      domain = meta.get("domain") or "engineering"
      delivs = meta.get("deliverables") or []
      deliv_line = f" Deliver: {', '.join(delivs)}." if delivs else ""
      meta["instruction"] = f"Complete {domain} task '{tid}': {title}.{deliv_line}"
    selected.append(meta)
  return selected


def resolve_configured_model(
    submission_yaml: pathlib.Path | None = None,
    override_model: str | None = None,
) -> str:
  """Resolves the configured model from CLI override, env, or Team A's `submission.yaml`."""
  if override_model:
    return override_model
  if os.environ.get("MODEL_NAME"):
    return os.environ["MODEL_NAME"]
  sub_path = submission_yaml or (TEAM_A_DIR / "submission.yaml")
  if sub_path.is_file():
    m = re.search(r"(?m)^model_api:\s*(\S+)", sub_path.read_text(encoding="utf-8"))
    if m:
      return m.group(1)
  return "gemini/gemini-3.5-flash-lite"


def build_failure_report(
    eval_result: EvalRunResult,
    *,
    model: str,
    label: str,
    dry_run: bool = False,
) -> str:
  """Formats a Markdown nightly failure-routing report for Team A."""
  stats = eval_result.summary.get("score_stats", {})
  fstats = eval_result.summary.get("failure_stats", {})
  lines = [
      f"# Team A Nightly Evaluation Report — `{eval_result.run_id}`",
      "",
      f"- **Timestamp (UTC):** {utc_now_iso()}",
      f"- **Team:** `ple-team-a`",
      f"- **Label:** `{label}`",
      f"- **Model:** `{model}`" + (" (dry-run / scripted)" if dry_run else ""),
      f"- **Tasks evaluated:** {stats.get('count', 0)}",
      f"- **Mean score:** **{stats.get('mean_score', 0.0):.3f}**",
      f"- **Pass rate (score == 1.0):** {stats.get('pass_rate_1_0', 0.0):.1%}",
      f"- **JSONL log:** `{eval_result.log_path}`",
      "",
      "## Per-Task Scores",
      "",
      "| Task | Score | Status | Failure Label | Responsible Component |",
      "|---|---:|---|---|---|",
  ]
  for tid, score in eval_result.scores.items():
    fl = eval_result.failure_labels.get(tid)
    lbl = fl["label"] if fl else "—"
    comp = COMPONENT_NAMES.get(fl["component"], fl["component"]) if fl else "—"
    status = "PASS" if score >= 1.0 and not fl else ("PARTIAL" if score > 0 else "FAIL")
    lines.append(f"| `{tid}` | {score:.3f} | {status} | {lbl} | {comp} |")

  lines.extend(["", "## Failure Routing by Responsible Component", ""])
  if not eval_result.classifications:
    lines.append("No failures recorded (all tasks scored 1.000).")
  else:
    by_comp = fstats.get("by_component", {})
    lines.append("| Component | Failures | Tasks |")
    lines.append("|---|---:|---|")
    for comp, count in by_comp.items():
      tids = [f"`{c.task_id}` ({c.label})" for c in eval_result.classifications if c.responsible_component == comp]
      lines.append(f"| {COMPONENT_NAMES.get(comp, comp)} | {count} | {', '.join(tids)} |")

  return "\n".join(lines) + "\n"


def _append_runs_csv(
    eval_result: EvalRunResult,
    csv_path: pathlib.Path,
    *,
    label: str,
    model: str,
) -> None:
  fields = [
      "label", "run", "model", "task", "score", "status", "kind",
      "seconds", "input_tokens", "cache_tokens", "output_tokens",
  ]
  new_file = not csv_path.exists()
  csv_path.parent.mkdir(parents=True, exist_ok=True)
  with csv_path.open("a", newline="", encoding="utf-8") as fh:
    writer = csv.DictWriter(fh, fieldnames=fields)
    if new_file:
      writer.writeheader()
    for ex in eval_result.executions:
      tid = str(ex.get("id") or "")
      tok = ex.get("tokens") or {}
      writer.writerow({
          "label": label,
          "run": eval_result.run_id,
          "model": model,
          "task": tid,
          "score": eval_result.scores.get(tid, 0.0),
          "status": ex.get("status", ""),
          "kind": ex.get("kind", "local"),
          "seconds": ex.get("seconds", ""),
          "input_tokens": tok.get("input", tok.get("input_tokens", "")),
          "cache_tokens": tok.get("cache", tok.get("cache_read", tok.get("cache_read_tokens", ""))),
          "output_tokens": tok.get("output", tok.get("output_tokens", "")),
      })


def run_nightly(
    *,
    results_path: pathlib.Path | None = None,
    dry_run: bool = False,
    model: str | None = None,
    label: str = "nightly",
    reports_dir: pathlib.Path | None = None,
    log_dir: pathlib.Path | None = None,
    generate_plots: bool = False,
) -> EvalRunResult:
  """Executes or ingests the Team A 8-task nightly evaluation."""
  resolved_model = resolve_configured_model(override_model=model)
  out_reports = pathlib.Path(reports_dir) if reports_dir else DEFAULT_REPORTS_DIR
  out_reports.mkdir(parents=True, exist_ok=True)
  run_id = new_run_id(f"team-a-{label}")

  if results_path is not None:
    p = pathlib.Path(results_path)
    if p.is_dir():
      p = p / "results.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    resolved_model = model or data.get("model") or resolved_model
    by_id = {str(t.get("id")): t for t in data.get("tasks", []) if isinstance(t, dict)}
    tasks = [by_id[tid] for tid in NIGHTLY_8_TASKS if tid in by_id]
    if not tasks:
      tasks = list(data.get("tasks", []))
    eval_res = run_eval_detailed(tasks, log_dir=log_dir, run_id=run_id, team="team-a")
  else:
    tasks = select_nightly_tasks()
    eval_res = run_eval_detailed(
        tasks,
        harness_dir=TEAM_A_DIR,
        log_dir=log_dir,
        run_id=run_id,
        scripted_model=dry_run,
        team="team-a",
    )

  # Store runs.csv, failure_labels.csv, and Markdown failure report inside P5's directory.
  runs_csv = out_reports / "nightly_runs.csv"
  labels_csv = out_reports / "nightly_failure_labels.csv"
  report_md = out_reports / f"{run_id}_report.md"

  _append_runs_csv(eval_res, runs_csv, label=label, model=resolved_model)
  export_failure_labels_csv(eval_res.classifications, labels_csv, run_name=run_id)
  report_md.write_text(
      build_failure_report(eval_res, model=resolved_model, label=label, dry_run=dry_run),
      encoding="utf-8",
  )

  if generate_plots:
    import pandas as pd
    from eval_tools import plots

    figs_dir = out_reports / "figs"
    figs_dir.mkdir(parents=True, exist_ok=True)
    plots.fig2(pd.read_csv(runs_csv), figs_dir)
    plots.fig3(pd.read_csv(labels_csv), figs_dir)

  return eval_res


def main(argv: list[str] | None = None) -> int:
  ap = argparse.ArgumentParser(description="Team A nightly 8-task evaluation (P5).")
  ap.add_argument("--results", type=pathlib.Path, help="Existing eval/run.py run dir or results.json to evaluate")
  ap.add_argument("--dry-run", "--mock", dest="dry_run", action="store_true",
                  help="Run Team A harness locally with PLE_SCRIPTED_MODEL=1 (no API key, no Docker)")
  ap.add_argument("--model", help="Model name override (default: Team A submission.yaml or MODEL_NAME)")
  ap.add_argument("--label", default="nightly", help="Run label for CSV and report")
  ap.add_argument("--reports-dir", type=pathlib.Path, default=DEFAULT_REPORTS_DIR)
  ap.add_argument("--log-dir", type=pathlib.Path, default=None)
  ap.add_argument("--plots", action="store_true", help="Also generate Fig 2 and Fig 3 in reports/figs/")
  ap.add_argument("--print-tasks", action="store_true", help="Print the 8-task comma-separated IDs and exit")
  args = ap.parse_args(argv)

  if args.print_tasks:
    print(",".join(NIGHTLY_8_TASKS))
    return 0

  res = run_nightly(
      results_path=args.results,
      dry_run=args.dry_run or (args.results is None),
      model=args.model,
      label=args.label,
      reports_dir=args.reports_dir,
      log_dir=args.log_dir,
      generate_plots=args.plots,
  )
  stats = res.summary["score_stats"]
  print(f"Nightly run {res.run_id} (team={res.team}): "
        f"tasks={stats['count']} mean_score={stats['mean_score']:.3f} "
        f"failures={res.summary['failure_stats']['total_failures']}")
  print(f"Log: {res.log_path}")
  return 0


if __name__ == "__main__":
  sys.exit(main())
