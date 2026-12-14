# ple-team-a

Team A's entry for **Physical-Engineering's Last Exam**. Members (Kaggle team): **Piyush (P1), Roshni (P3), Harshit (P5), Vansh (P8), Gazal (P10, strategy lead)**.

Strategy: currently **one agent + a strong verification loop** (`PLE_VERIFY_ROUNDS=2`). **Gazal (strategy lead) decides** whether to keep it or switch to planner → executor → reviewer.

| File | Owner | What it is |
|---|---|---|
| `harness.py` | P10 Gazal | Team A's strategy: `solve(session)` |
| `serve.py`, `submission.yaml` | P1 Piyush | Entry point and kit settings |
| `ple_core/` | copied from ple-core | Shared core. **Don't edit here**: change it in ple-core, then `python ../ple-core/scripts/sync_core.py .` |
| `experiments/ablations.md` | P5 Harshit | Every controlled change and its score |
| `writeup/WRITEUP.md` | section owners | The Kaggle writeup (≤ 2,000 words) |
| `artifacts/` | generated | Written by the kit's `eval/run.py`. Never edit by hand |

Test locally (no Docker, no key):

```bash
python ../ple-core/examples/dry_run.py --repo .
```

Before submitting, go through `SUBMISSION_CHECKLIST.md`.
