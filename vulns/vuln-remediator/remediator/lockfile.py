"""Lockfile regeneration.  [ENV-DEPENDENT: which lock tools are in use]

INTERFACE CONTRACT. A stale lock = a green build that fixed nothing, so whenever
a manifest changes the matching lock must be regenerated and the semver diff run
against the RESOLVED LOCK, not the manifest.

Dispatch on detected lockfile:
  poetry.lock      -> `poetry lock --no-update` (+ targeted bumps)
  Pipfile.lock     -> `pipenv lock`
  conda-lock.yml   -> `conda-lock` against internal channels
Confirm which tools the real repos actually use (ask the human) before wiring.
"""
from __future__ import annotations


def regenerate(repo_dir: str, lockfile_name: str, index_url: str, channels: list[str]) -> None:
    raise NotImplementedError(
        "Dispatch on lockfile type to the right lock tool against internal "
        "indices. Confirm which lock tools the fleet uses first."
    )


def read_resolved_pins(repo_dir: str, lockfile_name: str) -> dict:
    """Parse a lockfile into {name: version} for the semver diff."""
    raise NotImplementedError("Parse the specific lockfile format into {name: version}.")
