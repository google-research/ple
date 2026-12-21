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


def fig2(runs: pd.DataFrame, out: pathlib.Path) -> pathlib.Path:
  """Fig 2: Mean dev score vs mean tokens per task across configs/models."""
  out_file = out / "fig2_score_vs_cost.png"
  fig, ax = plt.subplots(figsize=(6.5, 4.2))
  if runs.empty:
    ax.set_title("Score vs cost (no data)")
    fig.tight_layout()
    fig.savefig(out_file, dpi=200)
    plt.close(fig)
    return out_file

  runs = runs.copy()
  for c in ("input_tokens", "output_tokens", "score"):
    runs[c] = pd.to_numeric(runs[c], errors="coerce").fillna(0.0)
  runs["label"] = runs["label"].fillna("unlabeled").astype(str)
  runs["tokens"] = runs["input_tokens"] + runs["output_tokens"]
  g = runs.groupby("label", as_index=False).agg(score=("score", "mean"), tokens=("tokens", "mean"))
  ax.scatter(g["tokens"] / 1e6, g["score"], s=70, zorder=3)
  for _, r in g.iterrows():
    ax.annotate(
        f"{r['label']} ({r['score']:.3f})",
        (r["tokens"] / 1e6, r["score"]),
        textcoords="offset points",
        xytext=(6, 5),
        fontsize=8,
    )
  ax.set_xlabel("Mean tokens per task (millions)")
  ax.set_ylabel("Mean dev score")
  ax.set_ylim(-0.05, 1.05)
  ax.set_title("Fig 2: Score vs Cost")
  ax.grid(alpha=0.3)
  fig.tight_layout()
  fig.savefig(out_file, dpi=200)
  plt.close(fig)
  return out_file


def fig3(labels: pd.DataFrame, out: pathlib.Path) -> pathlib.Path:
  """Fig 3: Failure distribution by failure label (and component breakdown if present)."""
  out_file = out / "fig3_failure_labels.png"
  fig, ax = plt.subplots(figsize=(6.5, 4.2))
  if labels.empty or "label" not in labels.columns:
    ax.set_title("Fig 3: Why tasks lost points (no failures)")
    fig.tight_layout()
    fig.savefig(out_file, dpi=200)
    plt.close(fig)
    return out_file

  counts = labels["label"].dropna().astype(str).value_counts().sort_values()
  if counts.empty:
    ax.set_title("Fig 3: Why tasks lost points (no failures)")
  else:
    ax.barh(counts.index, counts.values)
    ax.set_xlabel("Tasks")
    ax.set_title("Fig 3: Why tasks lost points")
    ax.grid(axis="x", alpha=0.3)
  fig.tight_layout()
  fig.savefig(out_file, dpi=200)
  plt.close(fig)

  # Provisional companion chart: failures attributed per component (P1-P10).
  if "part" in labels.columns and not labels["part"].dropna().empty:
    comp_counts = labels["part"].dropna().astype(str).value_counts().sort_values()
    cfig, cax = plt.subplots(figsize=(6.5, 4.2))
    cax.barh(comp_counts.index, comp_counts.values)
    cax.set_xlabel("Tasks")
    cax.set_title("Failures by Responsible Component (Provisional)")
    cax.grid(axis="x", alpha=0.3)
    cfig.tight_layout()
    cfig.savefig(out / "fig3_component_failures.png", dpi=200)
    plt.close(cfig)

  return out_file


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("runs_csv")
  ap.add_argument("labels_csv", nargs="?")
  ap.add_argument("--out", default="figs")
  a = ap.parse_args()
  out = pathlib.Path(a.out)
  out.mkdir(parents=True, exist_ok=True)
  fig2(pd.read_csv(a.runs_csv), out)
  if a.labels_csv and pathlib.Path(a.labels_csv).is_file():
    fig3(pd.read_csv(a.labels_csv), out)
  print(f"figures written to {out}/")


if __name__ == "__main__":
  main()
