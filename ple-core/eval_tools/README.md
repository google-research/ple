# eval_tools (owner: P5)

1. Run the kit: `uv run python eval/run.py <team repo> --tasks <ids>` (in the official `ple` clone).
2. Collect: `python eval_tools/collect.py <ple>/runs/<run dir> --label baseline --out runs.csv`
3. Label every task that scored below 1 in `failure_labels.csv`, with the part (P1–P10) that should fix it.
   Suggested labels: missing deliverable, wrong format, wrong number, wrong method/code clause,
   misread input, ran out of time, context overflow, model error, tool error.
4. Plot: `python eval_tools/plots.py runs.csv failure_labels.csv --out figs/` → Fig 2 and Fig 3.

Nightly subset: pick 8 dev tasks covering all four disciplines and every grading type, and keep it fixed so scores are comparable across nights.
