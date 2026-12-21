# Ablation log (owners: P5 + P6)

One row per controlled change. Same task subset, same model, same judge for every row.

| Date | Change | Tasks | Model | Mean score | Tokens / task | Minutes / task | Notes |
|---|---|---|---|---|---|---|---|
| 2026-12-15 | first baseline (core v0.1, 2 verify rounds) | 3 tasks: wind-diaphragm-shear, lv-cable-sizing, footing-settlement-verification | gemini-3.5-flash-lite (AI Studio key); judge: same model | **0.239** | 3.0 M in (2.6 M cached) / 44 k out | 11.8 | Dev-only model, not submittable. Azure B4ms VM (4 CPU / 16 GB). Per task below. |
| | baseline | 8-task subset | | | | | |

### 2026-12-15 first baseline, per task

| Task | Discipline | Grading | Score | Time | Input tokens (cached) | Output tokens |
|---|---|---|---|---|---|---|
| wind-diaphragm-shear | Structural | checks | 0.062 | 984 s | 3.97 M (3.74 M) | 47.6 k |
| lv-cable-sizing | Electrical | checks-judge | 0.188 | 930 s | 4.18 M (3.55 M) | 74.8 k |
| footing-settlement-verification | Civil | rubric | 0.468 | 216 s | 0.71 M (0.58 M) | 9.4 k |

All three ran end to end with no harness errors: every deliverable was written and `done` was sent. Scores are low because of the weakest model (3.5 Flash-Lite) and the starter strategy. The judge was the same Flash-Lite model, not the leaderboard's Claude Opus 5.5, so the rubric score is only indicative.

### P5 Nightly 8-task subset definition (Team A)

Fixed 8-task subset (2 per discipline; covers `checks`, `rubric`, and `checks-judge`):
`wind-diaphragm-shear`, `eor-review-corrections`, `foundation-strategy`, `footing-settlement-verification`, `lv-cable-sizing`, `mv-conveyance-study`, `data-hall-mep-routing`, `fire-test-validation-memo`.

- **2026-12-20 (P5):** Added `eval_tools` (`run_eval`, scoring, evidence-based P1–P10 failure routing, JSONL logging, Fig 2/Fig 3 plotting, and `eval_tools.nightly` runner targeting `ple-team-a`). Dry-run harness verification uses `PLE_SCRIPTED_MODEL=1` (synthetic/mock only; not a benchmark score).
