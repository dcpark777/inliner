"""Version policy: ceilings, semver classification, and resolved-diff checks.

Env-independent pure logic. Reads config/version-policy.yml and enforces the
"how far up may we bump" rules from two angles:

  * Prevention: `ceiling_for()` turns a policy into a constraint ceiling handed
    to the resolver, so it *cannot* pick a forbidden bump.
  * Enforcement: `check_resolved_diff()` diffs the resolved lock (old vs new)
    and catches bumps that slipped through — notably a major forced
    *transitively* that no direct ceiling would have caught.

`floor_exceeds_ceiling()` detects the "this vuln can only be fixed by a bump the
policy forbids" case, which must become a FLAG, never a silent force or drop.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path

try:
    from packaging.version import Version, InvalidVersion
except Exception as exc:  # pragma: no cover
    raise ImportError("policy.py requires the 'packaging' package") from exc

BUMP_ORDER = {"none": 0, "patch": 1, "minor": 2, "major": 3}


@dataclass
class Policy:
    max_bump: str = "minor"
    overrides: dict[str, str] = field(default_factory=dict)  # canonical name -> max_bump
    on_violation: str = "flag"                                # flag | drop | fail

    def effective_max_bump(self, canonical_name: str) -> str:
        return self.overrides.get(canonical_name, self.max_bump)


def load_policy(path: str | Path) -> Policy:
    """Load version-policy.yml. Falls back to safe defaults for missing keys."""
    import yaml  # local import so the module is usable without a config file
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    vp = data.get("version_policy", data)  # tolerate with/without top key
    return Policy(
        max_bump=vp.get("max_bump", "minor"),
        overrides={_norm(k): v for k, v in (vp.get("overrides") or {}).items()},
        on_violation=vp.get("on_violation", "flag"),
    )


def _norm(name: str) -> str:
    # Local light normalization to avoid a hard import cycle; mirror normalize.canonical.
    import re
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def classify_bump(old: str, new: str) -> str:
    """Classify old->new as none|patch|minor|major|downgrade|unknown."""
    try:
        o, n = Version(old), Version(new)
    except InvalidVersion:
        return "unknown"
    if n == o:
        return "none"
    if n < o:
        return "downgrade"
    orel = _release3(o)
    nrel = _release3(n)
    if nrel[0] != orel[0]:
        return "major"
    if nrel[1] != orel[1]:
        return "minor"
    if nrel[2] != orel[2]:
        return "patch"
    # Differs only in pre/post/dev segments — treat as patch-level.
    return "patch"


def _release3(v: Version) -> tuple[int, int, int]:
    rel = list(v.release) + [0, 0, 0]
    return rel[0], rel[1], rel[2]


def ceiling_for(current: str, max_bump: str) -> str | None:
    """Exclusive upper-bound constraint for a package, or None if unbounded.

    max_bump=major -> None (no ceiling)
    max_bump=minor -> "<{major+1}"      (forbid crossing a major)
    max_bump=patch -> "<{major}.{minor+1}" (forbid crossing a minor)
    """
    if max_bump == "major":
        return None
    try:
        cur = Version(current)
    except InvalidVersion:
        return None
    major, minor, _ = _release3(cur)
    if max_bump == "minor":
        return f"<{major + 1}"
    if max_bump == "patch":
        return f"<{major}.{minor + 1}"
    raise ValueError(f"unknown max_bump: {max_bump!r}")


def floor_exceeds_ceiling(current: str, floor: str, max_bump: str) -> bool:
    """True if the vuln-clearing floor requires a bump the policy forbids.

    This is the 'major-only fix' (or minor-only-under-patch-policy) FLAG trigger.
    """
    bump = classify_bump(current, floor)
    if bump in ("none", "patch", "downgrade", "unknown"):
        return bump == "unknown"  # unknown is conservatively a conflict to flag
    return BUMP_ORDER[bump] > BUMP_ORDER[max_bump]


@dataclass
class Violation:
    package: str
    old: str
    new: str
    bump: str
    allowed: str


def check_resolved_diff(
    old_pins: dict[str, str],
    new_pins: dict[str, str],
    policy: Policy,
) -> list[Violation]:
    """Diff resolved locks and return bumps exceeding the effective policy.

    Catches transitively-forced majors: any package whose resolved version moved
    more than its effective max_bump allows, whether or not it was a direct target.
    """
    violations: list[Violation] = []
    for pkg, new_v in new_pins.items():
        old_v = old_pins.get(pkg)
        if old_v is None:
            continue  # newly added dep; not a bump-of-existing
        canon = _norm(pkg)
        bump = classify_bump(old_v, new_v)
        if bump in ("none", "downgrade"):
            continue
        allowed = policy.effective_max_bump(canon)
        if bump == "unknown" or BUMP_ORDER.get(bump, 99) > BUMP_ORDER[allowed]:
            violations.append(Violation(pkg, old_v, new_v, bump, allowed))
    return violations
