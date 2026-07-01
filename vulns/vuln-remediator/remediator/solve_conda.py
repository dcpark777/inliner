"""Tier 1 conda solve wrapper.  [ENV-DEPENDENT: internal channels]

INTERFACE CONTRACT. Wrap `mamba create --dry-run --json` (use mamba, not conda —
the solve is the slow part) against the org's internal channels. Output: the
resolved package list as {name: version}, used both as the conda result and as
the freeze input for the hybrid handoff (solve_hybrid.freeze_conda_pins).
"""
from __future__ import annotations


def solve(spec: list[str], channels: list[str]) -> dict:
    """Return {'ok': True, 'pins': {name: version}} or {'ok': False, 'conflict': ...}."""
    raise NotImplementedError(
        "Wire to `mamba create --dry-run --json` against internal channels. "
        "Confirm channel flags and JSON shape in the real env first."
    )
