# ple-team-b

Team B's entry for **Physical-Engineering's Last Exam**. Members (Kaggle team): **Sumit (P2, strategy lead), Sania (P4), Ishika (P6), Ashmitha (P7), Aalikhya (P9)**.

Strategy: starts from the reference strategy (one agent + `PLE_VERIFY_ROUNDS=1`). **Sumit (strategy lead) decides** the team's approach; the original plan was planner → executor → reviewer on a stronger model.

| File | Owner | What it is |
|---|---|---|
| `harness.py` | P2 Sumit | Team B's strategy: `solve(session)` |
| `serve.py`, `submission.yaml` | Team B (P1 Piyush helps) | Entry point and kit settings |
| `ple_core/` | copied from ple-core | Shared core. **Don't edit here**: change it in ple-core, then `python ../ple-core/scripts/sync_core.py .` |
| `experiments/ablations.md` | P6 Ishika | Every controlled change and its score |
| `writeup/WRITEUP.md` | section owners | The Kaggle writeup (≤ 2,000 words) |
| `artifacts/` | generated | Written by the kit's `eval/run.py`. Never edit by hand |

Test locally (no Docker, no key):

```bash
python ../ple-core/examples/dry_run.py --repo .
```

Run dev tasks on the shared Azure VM (scores only):

```bash
python3 ple-core/scripts/check_entry.py ple-team-b --model-api gemini/gemini-3.5-flash-lite --env-file ~/ple-local.env --eval wind-diaphragm-shear
```

For the Kaggle submission this folder becomes its own repo (`submission.yaml` must be at the repo root). Before submitting, go through `SUBMISSION_CHECKLIST.md`.
