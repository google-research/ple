"""Figures for the writeups (owner: P5).

    python eval_tools/plots.py runs.csv failure_labels.csv --out figs/

Fig 2: mean score vs mean tokens per task, one point per label (config/model).
Fig 3: how many failed tasks fall under each failure label.
"""

import argparse
import pathlib

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402


def fig2(runs: pd.DataFrame, out: pathlib.Path):
  runs = runs.copy()
  for c in ("input_tokens", "output_tokens", "score"):
    runs[c] = pd.to_numeric(runs[c], errors="coerce").fillna(0)
  runs["tokens"] = runs["input_tokens"] + runs["output_tokens"]
  g = runs.groupby("label").agg(score=("score", "mean"), tokens=("tokens", "mean")).reset_index()
  fig, ax = plt.subplots(figsize=(6, 4))
  ax.scatter(g["tokens"] / 1e6, g["score"])
  for _, r in g.iterrows():
    ax.annotate(r["label"], (r["tokens"] / 1e6, r["score"]), textcoords="offset points", xytext=(5, 5))
  ax.set_xlabel("Mean tokens per task (millions)")
  ax.set_ylabel("Mean dev score")
  ax.set_title("Score vs cost")
  ax.grid(alpha=0.3)
  fig.tight_layout()
  fig.savefig(out / "fig2_score_vs_cost.png", dpi=200)


def fig3(labels: pd.DataFrame, out: pathlib.Path):
  counts = labels["label"].value_counts().sort_values()
  fig, ax = plt.subplots(figsize=(6, 4))
  ax.barh(counts.index, counts.values)
  ax.set_xlabel("Tasks")
  ax.set_title("Why tasks lost points")
  fig.tight_layout()
  fig.savefig(out / "fig3_failure_labels.png", dpi=200)


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("runs_csv")
  ap.add_argument("labels_csv", nargs="?")
  ap.add_argument("--out", default="figs")
  a = ap.parse_args()
  out = pathlib.Path(a.out)
  out.mkdir(parents=True, exist_ok=True)
  fig2(pd.read_csv(a.runs_csv), out)
  if a.labels_csv:
    fig3(pd.read_csv(a.labels_csv), out)
  print(f"figures written to {out}/")


if __name__ == "__main__":
  main()
