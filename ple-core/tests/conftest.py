import pathlib
import sys

CORE = pathlib.Path(__file__).resolve().parent.parent
for p in (CORE, CORE / "template", CORE / "examples"):
  sys.path.insert(0, str(p))
