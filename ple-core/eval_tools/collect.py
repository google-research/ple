"""Turn eval/run.py output into one CSV row per task (owner: P5).

    python eval_tools/collect.py <run dir or results.json> [...] --out runs.csv --label baseline

Each run directory written by the kit's eval/run.py holds results.json with
one entry per task: id, score, status, kind, seconds and tokens. We append
them to a CSV that the plots and the ablation log are built from.
"""

import argparse
import csv
import json
import pathlib

FIELDS = ["label", "run", "model", "task", "score", "status", "kind", "seconds",
          "input_tokens", "cache_tokens", "output_tokens"]


def rows_from(path: pathlib.Path, label: str):
  f = path / "results.json" if path.is_dir() else path
  if not f.is_file():
    raise FileNotFoundError(f"results.json not found at {f}")
  data = json.loads(f.read_text(encoding="utf-8"))
  model = data.get("model", "")
  run_name = f.parent.name or path.name
  for t in data.get("tasks", []):
    tok = t.get("tokens") or {}
    yield {
        "label": label or data.get("submission", ""),
        "run": run_name,
        "model": model,
        "task": t.get("id", ""),
        "score": t.get("score", 0.0),
        "status": t.get("status", ""),
        "kind": t.get("kind", ""),
        "seconds": t.get("seconds", ""),
        "input_tokens": tok.get("input", tok.get("input_tokens", "")),
        "cache_tokens": tok.get("cache", tok.get("cache_read", tok.get("cache_read_tokens", ""))),
        "output_tokens": tok.get("output", tok.get("output_tokens", "")),
    }


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("runs", nargs="+")
  ap.add_argument("--out", default="runs.csv")
  ap.add_argument("--label", default="")
  a = ap.parse_args()
  out = pathlib.Path(a.out)
  new = not out.exists()
  n = 0
  with out.open("a", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, FIELDS)
    if new:
      w.writeheader()
    for r in a.runs:
      for row in rows_from(pathlib.Path(r), a.label):
        w.writerow(row)
        n += 1
  print(f"appended {n} rows to {out}")


if __name__ == "__main__":
  main()
