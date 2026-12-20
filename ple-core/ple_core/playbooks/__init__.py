"""Discipline playbooks (owner: P4).

Contract:
    detect_discipline(instruction) -> "structural" | "civil" | "electrical"
                                      | "mechanical" | "general"
    playbook(discipline) -> str     the checklist (Markdown) for the system prompt

The checklists live in <discipline>.md next to this file. They say how a
licensed engineer would work through a task. Keep them general: never write
anything specific to one dev task (that breaks the fair-play rules).
"""

from __future__ import annotations

import pathlib
import re

HERE = pathlib.Path(__file__).parent
DISCIPLINES = ("structural", "civil", "electrical", "mechanical")

# Keyword weights. P4: tune these on the dev-task instructions.
KEYWORDS: dict[str, tuple[str, ...]] = {
    "structural": (
        "beam", "column", "girder", "slab", "seismic", "wind load", "gravity load",
        "moment", "shear", "deflection", "steel", "concrete", "rebar", "connection",
        "asce 7", "aisc", "aci 318", "joist", "truss", "lateral", "diaphragm",
        "buckling", "reinforcement", "retaining wall", "footing",
    ),
    "civil": (
        "settlement", "bearing capacity", "foundation", "grading", "drainage",
        "site", "geotechnical", "soil", "pile", "excavation", "earthwork",
        "stormwater", "pavement", "temporary works", "sequencing", "cost estimate",
        "fee", "survey", "retaining", "slope stability", "topography", "culvert",
        "utilities",
    ),
    "electrical": (
        "voltage", "current", "ampacity", "cable", "conductor", "feeder",
        "panel", "switchgear", "transformer", "breaker", "nec", "short circuit",
        "load calculation", "kva", "kw", "energization", "grounding", "arc flash",
        "ups", "generator", "one-line", "single-line", "earthing", "switchboard",
        "circuit", "single-line diagram",
    ),
    "mechanical": (
        "hvac", "cooling", "chiller", "duct", "pipe", "piping", "pump", "fan",
        "airflow", "cfm", "btu", "refrigerant", "mep", "clash", "tank",
        "corrosion", "fire test", "fire-resistance", "thermal", "heat",
        "equipment equivalency", "controls", "ashrae", "ventilation",
        "refrigeration", "boiler", "cooling tower",
    ),
}


def detect_discipline(instruction: str) -> str:
  """Picks the discipline whose keywords appear most often."""
  text = instruction.lower()
  scores = {
      d: sum(len(re.findall(r"\b" + re.escape(k) + r"\b", text)) for k in words)
      for d, words in KEYWORDS.items()
  }
  best = max(scores, key=scores.get)
  return best if scores[best] > 0 else "general"


def playbook(discipline: str) -> str:
  """Returns the general checklist plus the discipline's own one."""
  general = (HERE / "general.md").read_text(encoding="utf-8")
  if discipline in DISCIPLINES:
    return general + "\n\n" + (HERE / f"{discipline}.md").read_text(encoding="utf-8")
  return general
