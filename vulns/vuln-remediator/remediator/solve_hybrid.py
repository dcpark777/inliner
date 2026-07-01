"""Hybrid conda->pip ordered solve.  [ENV-DEPENDENT]

INTERFACE CONTRACT for the seam most likely to be gotten wrong. conda installs
first, then pip installs on top and can silently clobber conda-managed packages,
so a green conda solve + a green pip solve != a green combined env.

Procedure:
  1. solve_conda.solve(...)  -> conda pins
  2. freeze_conda_pins(conda_pins) -> a pip constraints.txt (name==version lines)
  3. solve_pip.solve(pip_constraints + floors + ceilings, ..., extra=[frozen])
     so pip physically cannot move a conda-managed package.
Either the pip layer solves within those pins (real green) or it errors on the
exact cross-layer conflict (catch it at Tier 1, not an hour into Jenkins).

This is the best-tested module in the system for this fleet — build it against a
real hybrid repo (Slice B) with fixtures, not by guessing.
"""
from __future__ import annotations


def freeze_conda_pins(conda_pins: dict) -> list[str]:
    """Turn resolved conda pins into pip constraint lines (name==version)."""
    return [f"{name}=={version}" for name, version in sorted(conda_pins.items())]


def solve(conda_spec: list[str], pip_constraints: list[str], channels: list[str],
          index_url: str) -> dict:
    """Ordered conda->freeze->pip solve. Return combined pins or a layered conflict."""
    raise NotImplementedError(
        "Implement the ordered conda->freeze->pip handoff against a real hybrid "
        "repo (Slice B). freeze_conda_pins() above is the deterministic core of it."
    )
