# P5 Evaluation Tooling — Complete Technical & Learning Guide (Team A)

**Owner:** P5 (Harshit — Team A)  
**Target Team:** `ple-team-a` (Team A members: P1 Piyush, P3 Roshni, P5 Harshit, P8 Vansh, P10 Gazal)  
**Owned Locations:** `ple-core/eval_tools/` and `ple-team-a/experiments/ablations.md`

---

## 1. Context: What Problem P5 Solves in the PLE Hackathon

**Physical-Engineering's Last Exam (PLE)** is an 85-task engineering benchmark (29 public dev tasks, 56 hidden test tasks) across **Structural, Civil, Electrical, and Mechanical** engineering. Each task runs inside an isolated container and asks for real engineering deliverables (`.docx`, `.pdf`, `.xlsx`, `.csv`, `.ifc`, `.py`, etc.), graded from `0.0` to `1.0` by:
- `checks`: deterministic programmatic checks
- `rubric`: LLM judge scoring against an expert rubric
- `checks-judge`: programmatic checks + targeted LLM judge calls

Inside our 10-person codebase (`ple-core` + `ple-team-a`):
- **P10 (Gazal)** & **P2 (Sumit)** build the agent strategy (`harness.solve` and `loop.run_loop`).
- **P1 (Piyush)** builds the platform (`Bridge`, `LocalBridge`, `ModelClient`, `taskbridge.Session`, `serve.py`).
- **P3 (Roshni)** builds document readers (`readers.parse_bytes`, `readers.read_doc`).
- **P4 (Sania)** builds discipline playbooks (`detect_discipline`, `playbook`).
- **P6 (Ishika)** builds context & budget management (`Context`, `Budget`).
- **P7 (Ashmitha)** builds engineering tools (`Toolbox`, `convert_units`, `MCPTools`).
- **P8 (Vansh)** builds the pre-submission verifier (`extract_checklist`, `verify`, `issues_prompt`).
- **P9 (Aalikhya)** builds deliverable writers (`render`, `write`, `final_message`).
- **P5 (Harshit — You)** builds **Evaluation Tooling (`eval_tools/`)**: running evaluations (`run_eval`), scoring tasks, classifying failures and routing them to `P1–P10`, logging structured JSONL records, running the nightly 8-task subset, maintaining Team A's ablation table, and generating **Fig 2** and **Fig 3** for the Kaggle writeup.

---

## 2. File Inventory (Everything Created or Modified by P5)

| File | Status | Purpose |
|---|---|---|
| `ple-core/eval_tools/__init__.py` | Created | Public package exports for `eval_tools` |
| `ple-core/eval_tools/runner.py` | Created | `run_eval(tasks) -> scores, failure_labels` & `run_eval_detailed(...)` |
| `ple-core/eval_tools/scoring.py` | Created | `ScoreConfig`, `ScoreBreakdown`, `score_task_result()`, `aggregate_scores()` |
| `ple-core/eval_tools/classifier.py` | Created | `FailureClassification`, `classify_failure()`, `summarize_failures()`, `export_failure_labels_csv()` |
| `ple-core/eval_tools/logging_utils.py` | Created | `EvalLogger`, `redact_text()`, `sanitize_value()`, `new_run_id()` |
| `ple-core/eval_tools/nightly.py` | Created | Fixed `NIGHTLY_8_TASKS` subset, `run_nightly()`, Markdown failure report, CLI |
| `ple-core/eval_tools/collect.py` | Modified | Converts `eval/run.py` `results.json` into `runs.csv` |
| `ple-core/eval_tools/plots.py` | Modified | Generates `fig2_score_vs_cost.png`, `fig3_failure_labels.png`, `fig3_component_failures.png` |
| `ple-core/eval_tools/README.md` | Modified | Updated documentation & Team A CLI commands |
| `ple-core/eval_tools/tests/test_eval_tools.py` | Created | 11 unit & integration tests covering all P5 requirements |
| `ple-core/eval_tools/report_p5.md` | Created | This technical & learning guide |
| `ple-team-a/experiments/ablations.md` | Modified | Preserved baseline rows; added Team A 8-task subset & P5 entry |

---

## 3. End-to-End Data Flow

```text
  Input `tasks`:
    - list of task dicts (local execution)
    - OR `results.json` / run dir from `eval/run.py`
    - OR custom `runner` / `executor` callables
         │
         ▼
  runner.py: run_eval_detailed(tasks, team="team-a")
    ├── 1. Normalize input (`_normalize_tasks`) — handles None/bad items safely
    ├── 2. Execute each task in `try/except`:
    │      - Local mode: copies `app_dir`/`files` into temp dir, creates `LocalBridge`,
    │        calls Team A's `ple-team-a/harness.py:solve(bridge)`,
    │        checks deliverables with `ple_core.readers` & `ple_core.verify`
    │      - Official results mode: reads `measured`, `score`, `reward`, `status`, `kind`
    ├── 3. Score (`scoring.score_task_result`) -> `ScoreBreakdown` in [0.0, 1.0]
    ├── 4. Classify if score < 1.0 or error (`classifier.classify_failure`)
    │      -> `FailureClassification` (label + P1..P10 or Unknown)
    ├── 5. Log (`logging_utils.EvalLogger`) -> `eval_tools/logs/<run_id>.jsonl`
    └── 6. Return `(scores, failure_labels)` from `run_eval(tasks)`
```

---

## 4. Deep Dive Into Every Module

### 4.1 Evaluation Runner (`eval_tools/runner.py`)
- **Required Contract:**
  ```python
  def run_eval(tasks: Any) -> tuple[dict[str, float], dict[str, dict[str, Any]]]:
  ```
  Returns `(scores, failure_labels)`:
  - `scores`: `{task_id: float_in_0_to_1}`
  - `failure_labels`: `{task_id: {"label": str, "component": str, "error_type": str, "explanation": str, "evidence": list[str]}}` (only for tasks with `score < 1.0` or an execution error).
- **How Team A's harness is loaded:** `_load_team_solve()` loads `ple-team-a/harness.py` dynamically via `importlib.util.spec_from_file_location` without modifying `ple-team-a` files.
- **Deliverable validation (`_check_deliverables`):**
  1. Maps each expected deliverable path through `bridge.local(rel)`.
  2. Checks file exists and size `> 0`.
  3. Parses `.docx`, `.xlsx`, `.xlsm`, `.pdf`, `.csv` with P3's `readers.parse_bytes()` and verifies `doc.kind != "binary"`.
  4. Runs P8's `verify.extract_checklist()` + `verify.verify(bridge, checklist, final_message)` to collect `[error]` / `[warning]` issues.
- **Fault isolation:** Invalid task entries (`None`, non-mapping items, missing `instruction`) or exceptions inside a task's solver are caught per task, recorded as `0.0` with `InvalidTaskInput` or the raised exception type, logged, and never crash the rest of the batch.

### 4.2 Scoring System (`eval_tools/scoring.py`)
- **Why separate from execution:** Keeping scoring in its own pure module makes it unit-testable, configurable, and transparent.
- **Two scoring paths in `score_task_result(task, execution, config=None)`:**
  1. **Official benchmark path (`source="official_grader"` or `"unmeasured"`):**
     - If `execution["measured"] is True`: uses `score` clamped to `[0.0, 1.0]`, or computes `reward / reward_scale`.
     - If `execution["measured"] is False` (e.g., Harbor/Docker/grader fault): returns `0.0` with `source="unmeasured"`.
  2. **Local heuristic rubric path (`source="rubric_heuristic"`):**
     Used when running locally via `LocalBridge` without Harbor graders. `ScoreConfig` defines 5 configurable weights (automatically normalized to sum to `1.0`):
     - `execution_success` (`0.20`): `1.0` if no error/timeout/cancel, else `0.0`
     - `task_completion` (`0.15`): `1.0` if `final_message` is non-empty, else `0.0`
     - `completeness` (`0.25`): fraction of expected deliverables created and non-empty
     - `validity` (`0.20`): fraction of expected deliverables that parse cleanly (not corrupt/binary)
     - `correctness` (`0.20`): evaluated against `task["expected"]` (`contains` substrings, `numeric` values with `rel_tol`, or `exact_final`).
     - **Missing expected output handling:** If `expected` is absent or empty, `correctness` returns `None` and its `0.20` weight is redistributed proportionally across the other 4 dimensions instead of penalizing the task.
     - **Crash cap:** If execution had an error, total heuristic score is capped at `0.25`.
- **Aggregation:** `aggregate_scores()` computes `count`, `mean_score`, `min_score`, `max_score`, `pass_rate_1_0` (`score >= 1.0`), and `pass_rate_0_5` (`score >= 0.5`).

### 4.3 Failure Classification & Component Routing (`eval_tools/classifier.py`)
- **Standard Failure Labels (`FAILURE_LABELS`):**
  `missing deliverable`, `wrong format`, `wrong number`, `wrong method/code clause`, `misread input`, `ran out of time`, `context overflow`, `model error`, `tool error`, `harness error`, `evaluator fault`, `unknown`.
- **Component Attribution Rules (`classify_failure`):**
  A failure is attributed to `P1`–`P10` **only when supported by evidence** (explicit `owner`/`component` metadata, traceback file path, `verify` issues, or specific error patterns):
  1. **Evaluator fault** (`kind` in `no trial`, `harbor failed`, `grader failed`, `task error`) -> `Unknown` (unless explicit owner).
  2. **Context overflow** (`ContextFull`, `context_length_exceeded`, `prompt is too long`) -> `P6` (Context & Budget).
  3. **Timeout / ran out of time** (`timeout`, `AgentTimeoutError`, `cancelled`) -> `P10` (for Team A) or `P2` (for Team B), or `P6` if budget-related.
  4. **Model / API error** (`ModelError`, `429`, `400:`, `503`, `APIError`) -> `P1` (Platform).
  5. **Missing / empty deliverable** (expected file missing or `verify` says `"does not exist"` / `"is empty"`) -> `P8` (Verifier) or traceback/explicit owner.
  6. **Invalid / corrupt format** (deliverable fails `parse_bytes` / `"does not open"`) -> `P9` (Deliverable Writer).
  7. **Tool error** (`tool ... failed` or `TaskError`) -> `P7` (Engineering Tools).
  8. **Traceback inspection (`_component_from_traceback`):** Maps deepest frame path to `ple_core/readers/` (`P3`), `ple_core/playbooks/` (`P4`), `eval_tools/` (`P5`), `context.py` (`P6`), `tools/` (`P7`), `verify/` (`P8`), `writers/` (`P9`), `bridge.py`/`model_client.py`/`taskbridge.py` (`P1`), `ple-team-a/harness.py` (`P10`).
  9. **No evidence / low rubric score:** Labeled `unknown` with `responsible_component="Unknown"` — never randomly assigned.
- **CSV Export:** `export_failure_labels_csv()` writes `task,run,label,part,note` matching `plots.py`.

### 4.4 Structured Logging & Secret Redaction (`eval_tools/logging_utils.py`)
- **Format:** JSON Lines (`.jsonl`), one JSON object per event (`task_result` and `run_summary`) in `ple-core/eval_tools/logs/<run_id>.jsonl`.
- **Fields logged per task:** `event`, `run_id`, `timestamp` (UTC ISO-8601), `task_id`, `status`, `score`, `duration_sec`, `failure_label`, `responsible_component`, `score_source`, `dimensions`, and `error` (`type`, `message`).
- **Security / Redaction:**
  - `redact_text()` masks `api_key=...`, `token=...`, `Bearer ...`, `sk-...`, `AIza...`, `hf_...`, `ghp_...`, and `https://user:pass@...`.
  - `sanitize_value()` recursively redacts any dict key containing `api_key`, `secret`, `password`, `auth_token`, or `hf_token`.

### 4.5 Nightly 8-Task Evaluation (`eval_tools/nightly.py`)
- **Fixed 8-Task Subset (`NIGHTLY_8_TASKS`):**
  Selected from `eval/dev_set.yaml` to cover all 4 engineering disciplines (2 each), all 3 grading modes (`checks`, `rubric`, `checks-judge`), and Team A's 3 baseline tasks from Dec 15:
  1. `wind-diaphragm-shear` (Structural, `checks`)
  2. `eor-review-corrections` (Structural, `checks-judge`)
  3. `foundation-strategy` (Civil, `checks-judge`)
  4. `footing-settlement-verification` (Civil, `rubric`)
  5. `lv-cable-sizing` (Electrical, `checks-judge`)
  6. `mv-conveyance-study` (Electrical, `checks`)
  7. `data-hall-mep-routing` (Mechanical, `checks`)
  8. `fire-test-validation-memo` (Mechanical, `rubric`)
- **Model Resolution (`resolve_configured_model`):** Checks `--model` CLI flag -> `MODEL_NAME` env var -> `model_api:` in `ple-team-a/submission.yaml` (`google-cloud/gemini-3.8-flash`) -> fallback `gemini/gemini-3.5-flash-lite`.
- **Modes:**
  - `--dry-run` / `--mock`: Runs Team A's `harness.solve` locally with `PLE_SCRIPTED_MODEL=1` (free, no Docker, no API key). *Note: `ScriptedModel` is written for `examples/toy_task`, so in dry-run mode the 8 dev tasks fail with `missing deliverable` and score `0.000`, which exercises the failure-routing and reporting pipeline end-to-end.*
  - `--results <dir/results.json>`: Ingests real `eval/run.py` results for the 8 tasks.
  - `--plots`: Calls `plots.fig2()` and `plots.fig3()` into `eval_tools/reports/figs/`.
  - Outputs written to `eval_tools/reports/`: `nightly_runs.csv`, `nightly_failure_labels.csv`, and `<run_id>_report.md`.

### 4.6 Visualization (`eval_tools/collect.py` & `eval_tools/plots.py`)
- **`collect.py`:** Reads `results.json` from `eval/run.py` run directories and appends rows (`label, run, model, task, score, status, kind, seconds, input_tokens, cache_tokens, output_tokens`) to `runs.csv`.
- **`plots.py`:**
  - **Fig 2 (`fig2_score_vs_cost.png`):** Scatter plot of Mean Dev Score vs. Mean Tokens per Task (millions) grouped by `label` (config/model).
  - **Fig 3 (`fig3_failure_labels.png`):** Horizontal bar chart of failed task counts by failure label (`Why tasks lost points`).
  - **Provisional Companion (`fig3_component_failures.png`):** Horizontal bar chart of failures grouped by responsible component (`part`: `P1`–`P10` or `Unknown`).

---

## 5. Verification & Commands (How to Check Everything Works)

Run from `d:\InternHackProject\ple`:

### 1. Run P5's 11 Unit & Integration Tests
```powershell
pytest ple-core/eval_tools/tests -v
```
Verified result: **11 passed in 15.53s** (`EXIT=0`), covering:
1. Successful evaluation (`test_1_successful_evaluation`)
2. Multi-task evaluation (`test_2_multiple_task_evaluation`)
3. Failed task isolation (`test_3_failed_task_execution_does_not_crash_batch`)
4. Invalid task input handling (`test_4_invalid_task_input_handled_gracefully`)
5. Missing expected output scoring (`test_5_missing_expected_output_scoring`)
6. Failure classification & P1–P10 attribution (`test_6_failure_classification_evidence_and_unknown`)
7. Score calculation & aggregation (`test_7_score_calculation_and_aggregation`)
8. JSONL logging & secret redaction (`test_8_logging_jsonl_and_secret_redaction`)
9. `collect.py` & Fig 2/Fig 3 plot generation (`test_9_visualization_generation_and_collect`)
10. Nightly 8-task subset & report (`test_10_nightly_eight_task_subset_and_report`)
11. Compatibility with Team A's `ple-team-a/harness.py` (`test_11_compatibility_with_team_a_harness`)

### 2. Verify Nightly 8-Task Subset & Dry-Run Report
```powershell
python -c "import sys; sys.path.insert(0, 'ple-core'); from eval_tools.nightly import main; sys.exit(main(['--print-tasks']))"
python -c "import sys; sys.path.insert(0, 'ple-core'); from eval_tools.nightly import main; sys.exit(main(['--dry-run', '--plots', '--label', 'team-a-dryrun']))"
```
Verified outputs created:
- JSONL log in `ple-core/eval_tools/logs/`
- `ple-core/eval_tools/reports/nightly_runs.csv`
- `ple-core/eval_tools/reports/nightly_failure_labels.csv`
- `ple-core/eval_tools/reports/<run_id>_report.md`
- `ple-core/eval_tools/reports/figs/fig2_score_vs_cost.png`, `fig3_failure_labels.png`, `fig3_component_failures.png`

### 3. Verify File Ownership Protection
```powershell
git status --short
```
Only files inside `ple-core/eval_tools/` and `ple-team-a/experiments/ablations.md` were created or modified. Zero teammate files (`P1–P4`, `P6–P10`) or Team B files (`ple-team-b/`) were touched.

### 4. Real VM / Docker Evaluation Commands (Next Step on GCP VM)
```bash
# Run Team A on the 8-task nightly subset using the official kit:
python3 ple-core/scripts/check_entry.py ple-team-a --env-file ~/ple-local.env --eval wind-diaphragm-shear,eor-review-corrections,foundation-strategy,footing-settlement-verification,lv-cable-sizing,mv-conveyance-study,data-hall-mep-routing,fire-test-validation-memo

# Evaluate, route failures to P1-P10, log JSONL, and generate Fig 2 & Fig 3:
python3 -c "import sys; sys.path.insert(0, 'ple-core'); from eval_tools.nightly import main; sys.exit(main(['--results', 'runs/<run_dir>/results.json', '--label', 'team-a-nightly', '--plots']))"
```
