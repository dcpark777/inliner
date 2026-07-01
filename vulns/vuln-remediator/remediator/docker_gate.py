"""Tier 2 Docker build gate.  [ENV-DEPENDENT: Jenkins arch/base image]

INTERFACE CONTRACT. The high-fidelity local proxy for Jenkins and the only thing
that faithfully reproduces conda-then-pip ordering. MUST build on an arch
matching Jenkins (x86), never the dev laptop, and is stricter for is_scientific
repos where binary-wheel/conda-build mismatch bites.

Confirm the Jenkins build arch and base image with the human, then build the
repo's real Dockerfile and return pass/fail + logs.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class BuildResult:
    green: bool
    log: str


def build(repo_dir: str, platform: str = "linux/amd64") -> BuildResult:
    raise NotImplementedError(
        "Run `docker build --platform <arch-matching-jenkins>` on the repo's "
        "Dockerfile. Confirm the Jenkins arch/base image first."
    )
