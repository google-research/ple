"""Create a team repo (ple-team-a / ple-team-b) from this core (owner: P1).

    python scripts/make_team_repo.py ../ple-team-a --name ple-team-a --verify-rounds 2

Copies ple_core/, requirements.txt, LICENSE and the files in template/ into
DEST. Existing team files (harness.py, writeup, ...) are never overwritten;
use scripts/sync_core.py to refresh only ple_core/ later.
"""

import argparse
import pathlib
import shutil

from sync_core import CORE, sync

TEMPLATE = CORE / "template"


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("dest")
  ap.add_argument("--name", required=True, help="leaderboard name, e.g. ple-team-a")
  ap.add_argument("--verify-rounds", type=int, default=1)
  a = ap.parse_args()
  dest = pathlib.Path(a.dest).resolve()
  dest.mkdir(parents=True, exist_ok=True)
  sync(dest)
  for src in TEMPLATE.rglob("*"):
    if src.is_dir() or "__pycache__" in src.parts:
      continue
    out = dest / src.relative_to(TEMPLATE)
    if out.exists():
      print(f"kept   {out.relative_to(dest)} (already there)")
      continue
    out.parent.mkdir(parents=True, exist_ok=True)
    text = src.read_text(encoding="utf-8")
    text = text.replace("__NAME__", a.name).replace("__ROUNDS__", str(a.verify_rounds))
    out.write_text(text, encoding="utf-8")
    print(f"wrote  {out.relative_to(dest)}")
  for extra in ("LICENSE", ".gitignore"):
    if not (dest / extra).exists():
      shutil.copy(CORE / extra, dest / extra)
  print(f"\nTeam repo ready at {dest}")


if __name__ == "__main__":
  main()
