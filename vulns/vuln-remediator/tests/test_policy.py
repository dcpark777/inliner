import textwrap
from pathlib import Path

from remediator.policy import (
    Policy, load_policy, classify_bump, ceiling_for,
    floor_exceeds_ceiling, check_resolved_diff,
)


def test_classify_bump():
    assert classify_bump("1.2.3", "1.2.3") == "none"
    assert classify_bump("1.2.3", "1.2.4") == "patch"
    assert classify_bump("1.2.3", "1.3.0") == "minor"
    assert classify_bump("1.2.3", "2.0.0") == "major"
    assert classify_bump("2.0.0", "1.9.9") == "downgrade"
    assert classify_bump("not-a-version", "1.0.0") == "unknown"


def test_ceiling_for():
    assert ceiling_for("1.4.2", "major") is None
    assert ceiling_for("1.4.2", "minor") == "<2"
    assert ceiling_for("1.4.2", "patch") == "<1.5"
    assert ceiling_for("0.9.0", "minor") == "<1"


def test_floor_exceeds_ceiling():
    # current 1.4.2, fix at 1.4.7 (patch) under minor policy -> fine
    assert floor_exceeds_ceiling("1.4.2", "1.4.7", "minor") is False
    # fix at 1.6.0 (minor) under minor policy -> fine
    assert floor_exceeds_ceiling("1.4.2", "1.6.0", "minor") is False
    # fix at 2.0.0 (major) under minor policy -> conflict (major-only fix -> FLAG)
    assert floor_exceeds_ceiling("1.4.2", "2.0.0", "minor") is True
    # fix at 1.6.0 (minor) under patch policy -> conflict
    assert floor_exceeds_ceiling("1.4.2", "1.6.0", "patch") is True
    # unknown version conservatively flags
    assert floor_exceeds_ceiling("weird", "1.0.0", "minor") is True


def test_effective_max_bump_overrides():
    p = Policy(max_bump="minor", overrides={"numpy": "patch"})
    assert p.effective_max_bump("numpy") == "patch"
    assert p.effective_max_bump("flask") == "minor"


def test_check_resolved_diff_catches_transitive_major():
    policy = Policy(max_bump="minor", overrides={"numpy": "patch"})
    old = {"flask": "2.0.0", "numpy": "1.24.0", "requests": "2.28.0"}
    new = {
        "flask": "2.1.0",     # minor, allowed
        "numpy": "1.25.0",    # minor, but numpy capped at patch -> violation
        "requests": "3.0.0",  # major -> violation (e.g. forced transitively)
    }
    violations = check_resolved_diff(old, new, policy)
    names = {v.package for v in violations}
    assert names == {"numpy", "requests"}
    assert all(v.allowed in ("patch", "minor") for v in violations)


def test_load_policy(tmp_path):
    cfg = tmp_path / "version-policy.yml"
    cfg.write_text(textwrap.dedent("""
        version_policy:
          max_bump: patch
          overrides:
            torch: patch
          on_violation: drop
    """), encoding="utf-8")
    p = load_policy(cfg)
    assert p.max_bump == "patch"
    assert p.on_violation == "drop"
    assert p.effective_max_bump("torch") == "patch"
