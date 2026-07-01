"""Stage 1: filesystem probe. Pure stdlib, no network, no model.

Detects dependency-manager type, manifest/lock paths, and a scientific-stack
heuristic. Output is provenance written into the state record — never
hand-maintained config.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from pathlib import Path
import re

PIP_MANIFESTS = ["requirements.txt", "requirements-dev.txt", "Pipfile", "pyproject.toml"]
CONDA_MANIFESTS = ["environment.yml", "environment.yaml"]
LOCKFILES = ["poetry.lock", "Pipfile.lock", "conda-lock.yml", "conda-lock.yaml"]
SCIENTIFIC = {"numpy", "scipy", "pandas", "torch", "pytorch", "tensorflow",
              "scikit-learn", "sklearn", "xgboost", "lightgbm", "opencv-python"}


@dataclass
class DetectResult:
    manager: str                       # "pip" | "conda" | "hybrid" | "unknown"
    manifests: list[str] = field(default_factory=list)
    lockfiles: list[str] = field(default_factory=list)
    has_pip_section_in_conda: bool = False
    is_scientific: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _has_pip_section(env_file: Path) -> bool:
    try:
        text = env_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return bool(re.search(r"^\s*-\s*pip\s*:", text, re.MULTILINE))


def _mentions_scientific(paths: list[Path]) -> bool:
    for p in paths:
        try:
            text = p.read_text(encoding="utf-8", errors="ignore").lower()
        except OSError:
            continue
        if any(pkg in text for pkg in SCIENTIFIC):
            return True
    return False


def detect(repo_path: str | Path) -> DetectResult:
    root = Path(repo_path)
    present_pip = [m for m in PIP_MANIFESTS if (root / m).is_file()]
    present_conda = [m for m in CONDA_MANIFESTS if (root / m).is_file()]
    present_locks = [l for l in LOCKFILES if (root / l).is_file()]

    pip_section = any(_has_pip_section(root / c) for c in present_conda)

    if present_conda and (present_pip or pip_section):
        manager = "hybrid"
    elif present_conda:
        manager = "conda"
    elif present_pip:
        manager = "pip"
    else:
        manager = "unknown"

    manifest_paths = [root / m for m in (present_pip + present_conda)]
    is_sci = _mentions_scientific(manifest_paths)

    notes: list[str] = []
    if manager == "unknown":
        notes.append("No recognized manifest found; flag for human review.")
    if present_conda and present_pip and not pip_section:
        notes.append("Both conda and pip manifests present but no pip: block in "
                     "environment.yml — confirm this is truly hybrid vs a vestigial file.")

    return DetectResult(
        manager=manager,
        manifests=present_pip + present_conda,
        lockfiles=present_locks,
        has_pip_section_in_conda=pip_section,
        is_scientific=is_sci,
        notes=notes,
    )


if __name__ == "__main__":
    import json, sys
    print(json.dumps(detect(sys.argv[1] if len(sys.argv) > 1 else ".").to_dict(), indent=2))
