"""Copy the shared core into a team repo (owner: P1).

    python scripts/sync_core.py ../ple-team-a

Replaces DEST/ple_core/ and DEST/requirements.txt with this repo's versions
and writes DEST/ple_core/CORE_VERSION with the core's git commit, so each team
repo records exactly which core it was built with. Never edit ple_core/ inside
a team repo: change it here, in ple-core, by pull request.
"""

import pathlib
import shutil
import subprocess
import sys

CORE = pathlib.Path(__file__).resolve().parent.parent


def sync(dest: pathlib.Path) -> None:
  target = dest / "ple_core"
  if target.exists():
    shutil.rmtree(target)
  shutil.copytree(CORE / "ple_core", target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
  shutil.copy(CORE / "requirements.txt", dest / "requirements.txt")
  try:
    sha = subprocess.run(["git", "-C", str(CORE), "rev-parse", "HEAD"], capture_output=True,
                         text=True, check=True).stdout.strip()
  except (subprocess.CalledProcessError, FileNotFoundError):
    sha = "uncommitted"
  (target / "CORE_VERSION").write_text(sha + "\n")
  print(f"synced ple_core/ ({sha[:12]}) into {dest}")


if __name__ == "__main__":
  sync(pathlib.Path(sys.argv[1]).resolve())
