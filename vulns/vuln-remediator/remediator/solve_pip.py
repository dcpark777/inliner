"""Tier 1 pip solve wrapper.  [ENV-DEPENDENT: internal index URLs]

INTERFACE CONTRACT. Wrap `uv pip compile` (preferred) or pip-tools/pip
`--dry-run --report`, pointed at the org's internal Artifactory index (never
public). Input: constraint lines (floors + policy ceilings). Output: resolved
pins {name: version} on success, or a structured conflict on failure.

Confirm the exact index env var / flag and output shape against the real
environment before trusting this. Keep the resolver's stdout/JSON parsing here;
policy classification stays in policy.py.
"""
from __future__ import annotations


def solve(constraints: list[str], index_url: str, extra_index_urls: list[str] | None = None) -> dict:
    """Return {'ok': True, 'pins': {name: version}} or {'ok': False, 'conflict': ...}."""
    raise NotImplementedError(
        "Wire to `uv pip compile` against the internal index. Confirm UV_INDEX_URL "
        "/ --index-url usage and JSON output shape in the real env first."
    )
