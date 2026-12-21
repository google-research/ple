"""P5-specific unit and integration tests for Team A evaluation tooling."""

from __future__ import annotations

import json
import pathlib
import sys

import pandas as pd
import pytest

EVAL_TOOLS_DIR = pathlib.Path(__file__).resolve().parents[1]
PLE_CORE_DIR = EVAL_TOOLS_DIR.parent
REPO_ROOT = PLE_CORE_DIR.parent

for p in (str(PLE_CORE_DIR), str(REPO_ROOT)):
  if p not in sys.path:
    sys.path.insert(0, p)

from eval_tools import (  # noqa: E402
    NIGHTLY_8_TASKS,
    ScoreConfig,
    aggregate_scores,
    classify_failure,
    export_failure_labels_csv,
    load_dev_set_index,
    plots,
    redact_text,
    run_eval,
    run_eval_detailed,
    run_nightly,
    score_task_result,
    select_nightly_tasks,
)
from eval_tools.collect import rows_from  # noqa: E402
from eval_tools.logging_utils import EvalLogger  # noqa: E402


def test_1_successful_evaluation(tmp_path):
  tasks = [
      {
          "id": "beam-ok",
          "instruction": "Compute moment and write output/report.docx.",
          "deliverables": ["output/report.docx"],
          "expected": {"contains": ["adequate"]},
          "runner": lambda t: {
              "status": "done",
              "final_message": "Beam is adequate. Wrote output/report.docx.",
              "deliverables_created": ["output/report.docx"],
              "deliverables_valid": ["output/report.docx"],
              "seconds": 0.12,
          },
      }
  ]
  res = run_eval_detailed(tasks, log_dir=tmp_path, team="team-a")
  assert res.scores == {"beam-ok": 1.0}
  assert res.failure_labels == {}
  assert res.log_path.is_file()


def test_2_multiple_task_evaluation(tmp_path):
  tasks = [
      {"id": "t1", "measured": True, "score": 1.0, "status": "done"},
      {"id": "t2", "measured": True, "score": 0.5, "status": "done"},
      {"id": "t3", "measured": True, "score": 0.0, "status": "error", "error": "ContextFull: too long"},
  ]
  res = run_eval_detailed(tasks, log_dir=tmp_path)
  assert res.scores == {"t1": 1.0, "t2": 0.5, "t3": 0.0}
  assert "t1" not in res.failure_labels
  assert "t2" in res.failure_labels
  assert res.failure_labels["t3"]["label"] == "context overflow"
  assert res.failure_labels["t3"]["component"] == "P6"


def test_3_failed_task_execution_does_not_crash_batch(tmp_path):
  def boom(_task):
    raise RuntimeError("unexpected failure in solver")

  tasks = [
      {"id": "bad-task", "instruction": "Run", "runner": boom},
      {"id": "good-task", "measured": True, "score": 1.0, "status": "done"},
  ]
  res = run_eval_detailed(tasks, log_dir=tmp_path)
  assert res.scores["bad-task"] == 0.0
  assert res.scores["good-task"] == 1.0
  assert "bad-task" in res.failure_labels
  assert res.failure_labels["bad-task"]["error_type"] == "RuntimeError"


def test_4_invalid_task_input_handled_gracefully(tmp_path, monkeypatch):
  monkeypatch.chdir(tmp_path)
  # Non-iterable / None returns empty dicts
  s_none, fl_none = run_eval(None)
  assert s_none == {} and fl_none == {}

  # Mixed invalid items in a list do not crash
  res = run_eval_detailed([123, {"id": "no-instr"}], log_dir=tmp_path)
  assert res.scores["invalid_task_0"] == 0.0
  assert res.scores["no-instr"] == 0.0
  assert res.failure_labels["invalid_task_0"]["error_type"] == "InvalidTaskInput"
  assert res.failure_labels["no-instr"]["error_type"] == "InvalidTaskInput"


def test_5_missing_expected_output_scoring():
  task = {"id": "no-expected", "deliverables": ["out.docx"]}
  exec_rec = {
      "status": "done",
      "final_message": "Done out.docx",
      "deliverables_created": ["out.docx"],
      "deliverables_valid": ["out.docx"],
  }
  bd = score_task_result(task, exec_rec)
  assert bd.score == 1.0
  assert "correctness" not in bd.dimensions


def test_6_failure_classification_evidence_and_unknown():
  # Missing deliverable -> P8
  fc_missing = classify_failure(
      {"id": "t-miss", "deliverables": ["output/memo.docx"]},
      {"status": "done", "deliverables_created": [], "deliverables_valid": []},
      score=0.35,
  )
  assert fc_missing is not None
  assert fc_missing.label == "missing deliverable"
  assert fc_missing.responsible_component == "P8"

  # Model error -> P1
  fc_model = classify_failure(
      {"id": "t-model"},
      {"status": "error", "error": "429 Rate limit exceeded", "error_type": "ModelError"},
      score=0.0,
  )
  assert fc_model is not None
  assert fc_model.label == "model error"
  assert fc_model.responsible_component == "P1"

  # Traceback pointing to P3 reader
  fc_tb = classify_failure(
      {"id": "t-tb"},
      {
          "status": "error",
          "error": "bad parse",
          "error_type": "ValueError",
          "traceback": 'File "ple_core/readers/__init__.py", line 60, in _pdf',
      },
      score=0.0,
  )
  assert fc_tb is not None
  assert fc_tb.responsible_component == "P3"

  # Unclassified low score -> Unknown (no random assignment)
  fc_unk = classify_failure({"id": "t-unk"}, {"status": "done"}, score=0.4)
  assert fc_unk is not None
  assert fc_unk.label == "unknown"
  assert fc_unk.responsible_component == "Unknown"


def test_7_score_calculation_and_aggregation():
  bd1 = score_task_result(
      {"id": "a"},
      {"measured": True, "reward": 3.0, "reward_scale": 4.0},
  )
  assert bd1.score == 0.75
  assert bd1.source == "official_grader"

  bd2 = score_task_result(
      {"id": "b"},
      {"measured": False, "kind": "harbor failed"},
  )
  assert bd2.score == 0.0
  assert bd2.source == "unmeasured"

  cfg = ScoreConfig(execution_success_weight=1.0, task_completion_weight=0.0,
                    completeness_weight=0.0, validity_weight=0.0, correctness_weight=0.0)
  bd3 = score_task_result({"id": "c"}, {"status": "done", "final_message": ""}, config=cfg)
  assert bd3.score == 1.0

  agg = aggregate_scores([bd1, bd2, bd3])
  assert agg["count"] == 3
  assert agg["mean_score"] == pytest.approx((0.75 + 0.0 + 1.0) / 3, abs=1e-5)


def test_8_logging_jsonl_and_secret_redaction(tmp_path):
  secret = "sk-testsecretkey1234567890"
  assert secret not in redact_text(f"OPENAI_API_KEY={secret}")

  logger = EvalLogger(run_id="test-run", log_dir=tmp_path)
  logger.log_task(
      task_id="t1",
      status="error",
      score=0.0,
      duration_sec=1.23,
      failure_label="model error",
      responsible_component="P1",
      error_details={"message": f"Bearer {secret}", "api_key": secret},
  )
  logger.log_summary({"mean_score": 0.0})

  lines = logger.log_path.read_text(encoding="utf-8").strip().splitlines()
  assert len(lines) == 2
  rec = json.loads(lines[0])
  assert rec["run_id"] == "test-run"
  assert rec["task_id"] == "t1"
  assert secret not in lines[0]
  assert rec["error"]["api_key"] == "[REDACTED]"


def test_9_visualization_generation_and_collect(tmp_path):
  run_dir = tmp_path / "team-a-run1"
  run_dir.mkdir()
  (run_dir / "results.json").write_text(
      json.dumps({
          "submission": "ple-team-a",
          "model": "google-cloud/gemini-3.8-flash",
          "tasks": [
              {"id": "wind-diaphragm-shear", "score": 0.8, "status": "done", "kind": "done",
               "seconds": 120, "tokens": {"input": 100000, "cache": 50000, "output": 5000}},
              {"id": "lv-cable-sizing", "score": 0.4, "status": "done", "kind": "done",
               "seconds": 90, "tokens": {"input": 80000, "cache": 20000, "output": 4000}},
          ],
      }),
      encoding="utf-8",
  )

  rows = list(rows_from(run_dir, "team-a-baseline"))
  assert len(rows) == 2
  runs_csv = tmp_path / "runs.csv"
  pd.DataFrame(rows).to_csv(runs_csv, index=False)

  fc = classify_failure({"id": "lv-cable-sizing"}, {"status": "done"}, score=0.4)
  labels_csv = export_failure_labels_csv([fc], tmp_path / "failure_labels.csv", run_name="run1")

  figs_dir = tmp_path / "figs"
  figs_dir.mkdir()
  f2 = plots.fig2(pd.read_csv(runs_csv), figs_dir)
  f3 = plots.fig3(pd.read_csv(labels_csv), figs_dir)
  assert f2.is_file() and f2.stat().st_size > 0
  assert f3.is_file() and f3.stat().st_size > 0
  assert (figs_dir / "fig3_component_failures.png").is_file()


def test_10_nightly_eight_task_subset_and_report(tmp_path):
  assert len(NIGHTLY_8_TASKS) == 8
  dev_index = load_dev_set_index()
  if dev_index:
    tasks = select_nightly_tasks()
    domains = {t["domain"] for t in tasks}
    gradings = {t["grading"] for t in tasks}
    assert len(domains) == 4
    assert {"checks", "rubric", "checks-judge"} <= gradings

  # Mock results.json for the 8-task nightly subset
  results_file = tmp_path / "results.json"
  results_file.write_text(
      json.dumps({
          "submission": "ple-team-a",
          "model": "gemini/gemini-3.5-flash-lite",
          "tasks": [
              {"id": tid, "measured": True, "score": 1.0 if i % 2 == 0 else 0.5,
               "status": "done", "kind": "done", "seconds": 10.0}
              for i, tid in enumerate(NIGHTLY_8_TASKS)
          ],
      }),
      encoding="utf-8",
  )

  res = run_nightly(
      results_path=results_file,
      label="test-nightly",
      reports_dir=tmp_path / "reports",
      log_dir=tmp_path / "logs",
      generate_plots=True,
  )
  assert len(res.scores) == 8
  assert (tmp_path / "reports" / "nightly_runs.csv").is_file()
  assert (tmp_path / "reports" / "nightly_failure_labels.csv").is_file()
  assert (tmp_path / "reports" / "figs" / "fig2_score_vs_cost.png").is_file()
  assert (tmp_path / "reports" / "figs" / "fig3_failure_labels.png").is_file()


def test_11_compatibility_with_team_a_harness(tmp_path):
  toy_app = PLE_CORE_DIR / "examples" / "toy_task" / "app"
  instruction = (PLE_CORE_DIR / "examples" / "toy_task" / "instruction.md").read_text(encoding="utf-8")
  tasks = [
      {
          "id": "toy-beam-check",
          "instruction": instruction,
          "app_dir": str(toy_app),
          "deliverables": ["output/report.docx"],
          "expected": {"contains": ["adequate"]},
      }
  ]
  res = run_eval_detailed(
      tasks,
      harness_dir=REPO_ROOT / "ple-team-a",
      log_dir=tmp_path / "logs",
      scripted_model=True,
      team="team-a",
  )
  assert res.scores["toy-beam-check"] == 1.0
  assert res.failure_labels == {}
