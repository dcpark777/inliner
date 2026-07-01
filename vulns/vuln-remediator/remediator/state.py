"""Per-repo state record. The async boundary (Stage 9) writes this and the
session exits; the reconciliation pass (Stages 10-12) resumes from it.

Forward-compat: campaign_id and wave are stubbed (null) in v1 and used by the
v2 campaign/wave machinery. Keep them here now to avoid a later migration.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from pathlib import Path
from datetime import datetime, timezone
import json

SCHEMA_VERSION = 1


@dataclass
class VulnRecord:
    pkg_canonical: str
    floor_version: str
    priority: str | None = None
    has_fix: bool = True
    outcome: str = "pending"          # pending|fixed|dropped|flagged
    reason: str | None = None         # WHY dropped/flagged — rationale, not just result


@dataclass
class RepoState:
    repo_path: str
    schema_version: int = SCHEMA_VERSION
    detect: dict = field(default_factory=dict)     # DetectResult.to_dict()
    branch: str | None = None
    pr_number: int | None = None
    commit_sha: str | None = None
    tier: str | None = None                        # patch|minor|major
    batch: list[VulnRecord] = field(default_factory=list)
    dropped: list[VulnRecord] = field(default_factory=list)
    flags: list[VulnRecord] = field(default_factory=list)
    rationale: list[str] = field(default_factory=list)
    jenkins_status: str = "not_started"            # not_started|running|green|red|stale
    attribution_hypothesis: str | None = None
    # --- forward-compat stubs (v2) ---
    campaign_id: str | None = None
    wave: int | None = None
    # --- audit ---
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def touch(self) -> None:
        self.updated_at = datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> dict:
        return asdict(self)

    def save(self, path: str | Path) -> None:
        self.touch()
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "RepoState":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        raw["batch"] = [VulnRecord(**v) for v in raw.get("batch", [])]
        raw["dropped"] = [VulnRecord(**v) for v in raw.get("dropped", [])]
        raw["flags"] = [VulnRecord(**v) for v in raw.get("flags", [])]
        return cls(**raw)
