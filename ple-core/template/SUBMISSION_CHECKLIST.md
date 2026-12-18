# Final submission checklist (owner: P1, with P5)

- [ ] `ple_core/` refreshed from ple-core v1.0 (`python ../ple-core/scripts/sync_core.py .`)
- [ ] `submission.yaml` names the model we submit; `artifacts/` were made with that same model
- [ ] `uv run python -m kit check <this repo>` ends with **ready to submit**
- [ ] Full dev run: `uv run python eval/run.py <this repo>` wrote `artifacts/` (never edited by hand)
- [ ] `uv run python -m kit artifacts <this repo>` passes; artifacts/ < 512 MiB and < 10,000 files
- [ ] `git add -A && git commit`; record the 40-character SHA: `git rev-parse HEAD`
- [ ] Repo pushed to GitHub; made public at competition close
- [ ] Writeup ≤ 2,000 words, cover image + 3 figures, repo link + SHA at the top, judge model named
- [ ] Writeup **submitted** on Kaggle (not just saved as a draft)
- [ ] Writeup link sent to Prof. Kumar
