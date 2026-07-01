"""Thin wrappers over the GitHub CLI (`gh`).

`gh` is a standard, public tool with a stable JSON interface, so these are
env-independent except for runtime auth and the target repo. Mend issue *body
parsing* deliberately lives in parse_issues.py (env-dependent on Mend's format);
this module only fetches raw issues and performs PR operations.

The idempotency query (`find_open_remediation_pr`) matches on the vuln set, not
just the branch name — a crash between push and state-write can orphan a PR, so
GitHub is the source of truth and local state is only a cache.
"""
from __future__ import annotations
import json
import subprocess
from dataclasses import dataclass


class GhError(RuntimeError):
    pass


def _gh(args: list[str], cwd: str | None = None) -> str:
    proc = subprocess.run(
        ["gh", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise GhError(f"gh {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


@dataclass
class RawIssue:
    number: int
    title: str
    body: str
    labels: list[str]


def list_open_issues(repo_dir: str, label: str | None = None) -> list[RawIssue]:
    """Fetch open issues (optionally filtered by a Mend label) as raw records.

    Parsing the body into structured vuln records is parse_issues.py's job.
    """
    args = ["issue", "list", "--state", "open", "--limit", "500",
            "--json", "number,title,body,labels"]
    if label:
        args += ["--label", label]
    out = _gh(args, cwd=repo_dir)
    issues = []
    for it in json.loads(out):
        issues.append(RawIssue(
            number=it["number"],
            title=it.get("title", ""),
            body=it.get("body", "") or "",
            labels=[l["name"] for l in it.get("labels", [])],
        ))
    return issues


def comment_on_issue(repo_dir: str, number: int, body: str) -> None:
    _gh(["issue", "comment", str(number), "--body", body], cwd=repo_dir)


@dataclass
class OpenPr:
    number: int
    title: str
    head: str
    body: str


def list_open_prs(repo_dir: str, head_prefix: str | None = None) -> list[OpenPr]:
    out = _gh(["pr", "list", "--state", "open", "--limit", "200",
               "--json", "number,title,headRefName,body"], cwd=repo_dir)
    prs = []
    for pr in json.loads(out):
        head = pr.get("headRefName", "")
        if head_prefix and not head.startswith(head_prefix):
            continue
        prs.append(OpenPr(pr["number"], pr.get("title", ""), head, pr.get("body", "") or ""))
    return prs


def find_open_remediation_pr(
    repo_dir: str,
    vuln_ids: set[str],
    head_prefix: str = "vuln-remediation/",
    marker_prefix: str = "<!-- vuln-set:",
) -> OpenPr | None:
    """Idempotency check: return an existing remediation PR covering the same
    vuln set, if any. Matches on an embedded marker comment listing the vuln
    ids, so re-runs (Mend reopens) don't create duplicates.

    The PR body is expected to contain a hidden marker like:
        <!-- vuln-set: CVE-1,CVE-2,CVE-3 -->
    written at PR-creation time (Stage 8/9).
    """
    for pr in list_open_prs(repo_dir, head_prefix=head_prefix):
        marker = _extract_marker(pr.body, marker_prefix)
        if marker is not None and marker == set(vuln_ids):
            return pr
    return None


def _extract_marker(body: str, marker_prefix: str) -> set[str] | None:
    for line in body.splitlines():
        line = line.strip()
        if line.startswith(marker_prefix):
            inner = line[len(marker_prefix):].split("-->")[0].strip()
            return {x.strip() for x in inner.split(",") if x.strip()}
    return None


def make_marker(vuln_ids: set[str], marker_prefix: str = "<!-- vuln-set:") -> str:
    """Build the hidden PR-body marker embedding the vuln set for idempotency."""
    return f"{marker_prefix} {','.join(sorted(vuln_ids))} -->"


def create_pr(
    repo_dir: str,
    head: str,
    base: str,
    title: str,
    body: str,
    draft: bool = False,
) -> int:
    """Open a PR and return its number. Never auto-merges."""
    args = ["pr", "create", "--head", head, "--base", base,
            "--title", title, "--body", body]
    if draft:
        args.append("--draft")
    out = _gh(args, cwd=repo_dir)
    # gh prints the PR URL; extract the trailing number.
    url = out.strip().splitlines()[-1]
    try:
        return int(url.rstrip("/").split("/")[-1])
    except ValueError as exc:
        raise GhError(f"could not parse PR number from: {url!r}") from exc
