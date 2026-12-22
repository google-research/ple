# Rules and scoring

See the
[Kaggle competition page](https://www.kaggle.com/competitions/physical-engineerings-last-exam)
and its
[official rules](https://www.kaggle.com/competitions/physical-engineerings-last-exam/rules)
for competition rules, eligibility, timeline, submission instructions,
evaluation stages, ranking, and dev-artifact and fair-play requirements. If
anything in this repository differs from the Kaggle competition page, the Kaggle
page governs.

## Scoring

Each task scores from `0` to `1` (the reward its grader returns divided by the
task's maximum).

Tasks graded on constraints and a design objective (in the dev set, tasks whose
grader includes `tests/paper_score.py`) score each deliverable item as
`s = 0.4 p + 0.6 G O'`, and take the mean of `s` across items:

- `p` is the fraction of constraints met.
- `G` is `1` if every hard constraint (safety and feasibility) is met and `0` otherwise, so breaking any hard constraint caps the item score at `0.4`.
- `O' = clip((O - O_naive) / (1 - O_naive), 0, 1)` compares the design's objective `O` (`1` only at the task's certified bound; for cost minimization, the certified lower bound divided by the design's cost) against `O_naive`, the objective of an unoptimized compliant baseline (`0` if the task has no baseline).

A run's score is the mean across all tasks in the set, and any task without a
result in that run scores `0`.

Rubric tasks and `checks-judge` tasks are scored by an LLM judge. Local dev-set
runs use the judge you configure ([`eval/README.md`](../eval/README.md#before-you-run)),
so scores can vary slightly across judges.
