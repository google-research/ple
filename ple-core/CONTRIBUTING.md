# Contributing

1. **Work on a branch** named after your part: `p3/pdf-tables`, `p8/recompute-calcs`.
2. **Stay in your folder** (see the table in README.md). If you need something from another part, ask its owner or open an issue; don't edit their files.
3. **Keep the contract.** `tests/test_contracts.py` fixes the function names and arguments each part gives the others. Changing one needs agreement from every part that calls it, in the same PR.
4. **Before you open a PR:** `pytest -q` and `python examples/dry_run.py` must both pass.
5. **Test on real tasks** before merging anything that changes agent behaviour: run 2–3 dev tasks with the kit and paste the scores in the PR.
6. **One reviewer** (the P1 owner or the strategy lead of your team) approves; then squash-merge.
7. **Never commit** API keys, `.env` files, dev-task files or `artifacts/` into this repo.

## Schedule

- 15–16 Dec: skeleton works end to end (done: starter code + dry run).
- 17–28 Dec: each owner improves their part through PRs; nightly 8-task eval from 18 Dec (P5).
- 1 Jan: tag `v1.0`; only bug fixes after this.
- 2–4 Jan: each team syncs v1.0, runs all 29 dev tasks, writes and submits its writeup.
