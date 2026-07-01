"""Reconciliation pass: poll Jenkins, staleness, attribution input.  [ENV-DEPENDENT]

INTERFACE CONTRACT for the async-boundary follow-up. Runs as a separate resumable
process from the build pass (a `claude -p` session must not sit pinned for an
hour). Resumes from the RepoState written at Stage 9.

  - poll(): query the PR's Jenkins status (green/red/running).
  - check_base_staleness(): main moved during the ~1h build -> bounded
    rebase-retry, then flag. Do not chase a moving base forever.
  - Red -> hand the build log + batch + rationale to the model for an
    attribution HYPOTHESIS (never presented as fact). Do not bisect by pushing.

Confirm how Jenkins status surfaces on PRs (checks API vs external) with the human.
"""
from __future__ import annotations


def poll(repo_dir: str, pr_number: int) -> str:
    """Return 'green' | 'red' | 'running'."""
    raise NotImplementedError("Wire to the PR's Jenkins check status in the real env.")


def check_base_staleness(repo_dir: str, base: str, commit_sha: str) -> bool:
    """True if base advanced past the PR's base -> needs rebase-retry."""
    raise NotImplementedError("Compare PR base to current base ref.")
