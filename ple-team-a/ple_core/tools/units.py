"""Unit conversion with pint (owner: P7)."""

from __future__ import annotations

import functools


@functools.cache
def _ureg():
  import pint

  return pint.UnitRegistry()


def convert_units(value: float, from_unit: str, to_unit: str) -> float:
  """convert_units(1, "kip*ft", "kN*m") -> 1.3558...  Raises ValueError on bad units."""
  ureg = _ureg()
  try:
    return float(ureg.Quantity(float(value), from_unit).to(to_unit).magnitude)
  except Exception as exc:  # pint raises several error types
    raise ValueError(f"cannot convert {from_unit} to {to_unit}: {exc}") from exc
