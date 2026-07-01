"""Stage 2: parse Mend issues into structured vuln records.  [ENV-DEPENDENT]

INTERFACE CONTRACT ONLY. The implementation must be written against a REAL Mend
issue body (get one from the human -> tests/fixtures/). Do not guess the format:
guessing here is exactly the "confident-but-wrong" failure mode the whole design
guards against.

Given the raw issue text, extract for each vuln:
  - the vulnerable package name (as Mend spells it; canonicalize via normalize.py)
  - the fixed/floor version if present (-> `floor_version`)
  - whether a suggested fix exists (-> `has_fix`)
  - priority / severity

Return VulnRecord-shaped dicts consumed by Stage 3. Package-name matching against
manifest tokens is normalize.find_in_manifest(); an unmatched name is a FLAG.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class ParsedVuln:
    pkg_mend: str            # name exactly as Mend wrote it
    floor_version: str | None
    has_fix: bool
    priority: str | None
    source_issue: int


def parse_issue_body(body: str, issue_number: int) -> list[ParsedVuln]:
    """Parse one Mend issue body into >=1 ParsedVuln.

    IMPLEMENT AGAINST A REAL FIXTURE. See tests/fixtures/ (populate from a real
    Mend issue supplied by the human) and add table-driven tests before relying
    on this in the pipeline.
    """
    raise NotImplementedError(
        "parse_issue_body needs a real Mend issue body. Get a sample from the "
        "human, save it to tests/fixtures/, then implement + test."
    )
