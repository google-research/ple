# eval_tools (owner: P5 — Team A)

Reusable evaluation tooling for **Team A (`ple-team-a`)**:

- `runner.py`: `run_eval(tasks) -> scores, failure_labels` and `run_eval_detailed(...)`
- `scoring.py`: transparent, configurable scoring (`ScoreConfig`, `score_task_result`, `aggregate_scores`)
- `classifier.py`: evidence-based failure classification & P1–P10 attribution (`classify_failure`, `export_failure_labels_csv`)
- `logging_utils.py`: structured JSONL execution logging with secret redaction (`EvalLogger`)
- `nightly.py`: Team A 8-task nightly evaluation runner (`NIGHTLY_8_TASKS`)
- `collect.py`: converts `eval/run.py` `results.json` into `runs.csv`
- `plots.py`: generates Fig 2 (`fig2_score_vs_cost.png`), Fig 3 (`fig3_failure_labels.png`), and provisional component breakdown (`fig3_component_failures.png`)

## Nightly 8-task subset (Team A)

Covers all four disciplines and all three grading types (`checks`, `rubric`, `checks-judge`):
1. `wind-diaphragm-shear` (Structural, `checks`)
2. `eor-review-corrections` (Structural, `checks-judge`)
3. `foundation-strategy` (Civil, `checks-judge`)
4. `footing-settlement-verification` (Civil, `rubric`)
5. `lv-cable-sizing` (Electrical, `checks-judge`)
6. `mv-conveyance-study` (Electrical, `checks`)
7. `data-hall-mep-routing` (Mechanical, `checks`)
8. `fire-test-validation-memo` (Mechanical, `rubric`)

## Common commands

```bash
# 1. Dry-run Team A nightly 8-task evaluation (free, no Docker, no API key)
python -m eval_tools.nightly --dry-run --plots

# 2. Run the 8-task subset on Team A with the official kit
python ple-core/scripts/check_entry.py ple-team-a --env-file ~/ple-local.env --eval $(python -m eval_tools.nightly --print-tasks)

# 3. Collect results and plot Fig 2 & Fig 3
python ple-core/eval_tools/collect.py runs/<run_dir> --label team-a-v1 --out runs.csv
python ple-core/eval_tools/nightly.py --results runs/<run_dir>/results.json --label team-a-v1 --plots
python ple-core/eval_tools/plots.py runs.csv ple-core/eval_tools/reports/nightly_failure_labels.csv --out figs/

# 4. Run P5 unit & integration tests
pytest ple-core/eval_tools/tests -q
```
