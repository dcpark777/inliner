---
name: remediate-vulns
description: >
  Remediate dependency vulnerabilities on a single repo by reading its Mend
  issues, translating each into a version-floor constraint, solving with a real
  resolver under policy ceilings, validating locally (Tier 1 solve + Tier 2
  Docker), and opening ONE green, human-reviewable PR. Use this whenever asked
  to fix, remediate, patch, or resolve dependency vulnerabilities / Mend issues /
  CVEs on a repo, or to produce a security-bump PR — even if "skill" is never
  mentioned. Single-repo (v1); fleet/campaign work is out of scope here.
---

# Vulnerability Remediation Playbook (v1, single repo)

This is the **procedure**. Policy values live in `config/version-policy.yml`;
repo facts are **detected**, never declared. The deterministic work is done by
the `remediator/` package — call it; don't reimplement resolution or semver
logic in prose. The model's job is only the four judgment edges: parsing Mend
issues, writing PR/flag prose, red-build attribution, and genuine solver
ambiguity.

**Golden rule:** the failure mode to prevent is a *confident green that didn't
actually fix the vuln or didn't actually work*. Every gate below exists to make
the tool loudly honest about what it could NOT do. When in doubt, **flag, don't
force and don't silently drop.**

## Before you start

1. Read the manager-specific reference once you know the manager (below).
2. Confirm the `remediator/` core imports and `pytest` is green.
3. Confirm internal index URLs are configured (nothing resolves against public
   indices — no egress).
4. Confirm a real Mend issue fixture exists so `parse_issues.py` is validated.
   If Mend's format has never been seen, STOP and ask the human for a sample.

## Stage sequence

Run in order. Each gate can divert to a **flag** or a **drop-with-reason**;
record the reason in the state record every time.

### 1. Detect  ·  script
`python -m remediator.detect <repo>` → `{manager, manifests, lockfiles, is_scientific, notes}`.
`manager == "unknown"` → flag and stop. Then read the matching reference:
`references/pip.md`, `references/conda.md`, or `references/hybrid.md`.

### 2. Parse issues  ·  model
Fetch open Mend issues via `remediator/gh.list_open_issues`. Parse each body
with `remediator/parse_issues.parse_issue_body` into `(pkg, floor_version,
has_fix, priority)`. For each package, resolve its manifest token with
`remediator/normalize.find_in_manifest`.
- No suggested fix / no floor version → **flag** (no-fix).
- Unmatched package name → **flag** (name-normalization); never skip silently.

### 3. Compose batch + Tier 1 solve  ·  script (model only on ambiguity)
Load policy with `remediator/policy.load_policy`. For each vuln, check
`policy.floor_exceeds_ceiling(current, floor, effective_max_bump)`:
- If the floor needs a bump the policy forbids → **flag** (major-only fix); do
  not force it into the batch.
Otherwise add the floor `pkg >= floor` plus the ceiling `policy.ceiling_for(...)`
to the constraint set and solve (see the manager reference for the exact solver).

Run the **batch-stop loop in memory** (do not spawn a call per candidate):
add candidate → solve → if conflict, drop it back out (record reason) → continue.
Stop adding when: the next candidate conflicts; it crosses a semver tier
(patch/minor/major never mix in one batch); or a size cap is reached (keep
batches diagnosable). **Majors always isolate** — one PR each, never batched.

### 4. Apply + regenerate lockfile  ·  script
Apply the resolved pins to the manifest(s). If a lockfile exists, **regenerate
it** with `remediator/lockfile.regenerate` — a stale lock is a green build that
fixed nothing. **Gate:** if a lock exists and wasn't regenerated, hard-stop.

### 5. Re-scan resolved set  ·  script  ·  OPEN in v1
If an internal advisory mirror is configured, scan the resolved set for
introduced vulns. If not, this gate is **open**: note in the PR body that Mend
catches any regression next cycle. Do not fake closure.

### 6. Tier 2 Docker build  ·  script  ·  MANDATORY for hybrid
`remediator/docker_gate.build` on an **arch matching Jenkins**. Stricter for
`is_scientific` repos. Red here → diagnose locally, drop the suspect, re-solve.
**Never push to let Jenkins tell you what a local build already can.**

### 7. Semver diff / policy check  ·  script
Read old vs new resolved pins from the lock (`lockfile.read_resolved_pins`) and
run `policy.check_resolved_diff`. Any violation (notably a **transitively-forced
major**) → apply `policy.on_violation` (flag / drop / fail).

### 8. Write PR body + flag comments  ·  model
The honesty surface. The body must list: fixed, dropped (with reasons), flagged
(with reasons), and any open gate (e.g. Stage 5). Embed the idempotency marker
via `remediator/gh.make_marker(vuln_ids)` in the body. Add explanatory comments
on the relevant Mend issues with `gh.comment_on_issue`.

### 9. Push + open PR + write state  ·  script  ·  ASYNC BOUNDARY
Before creating the PR, call `gh.find_open_remediation_pr(vuln_ids)`; if one
exists, update rather than duplicate. Push the branch, `gh.create_pr`, then write
the `RepoState` (`remediator/state.py`) including `branch`, `pr_number`,
`commit_sha`, batch, dropped, flags, and rationale. **Then exit.** Do not wait
for Jenkins in this session.

## After the boundary (separate reconciliation run — not this skill)
Poll Jenkins, bounded rebase-retry on base staleness, and — on red — produce an
attribution **hypothesis** (never fact; never bisect by pushing). A human merges.
**Never auto-merge.**

## Hard-transitive investigation
When a transitive's origin is unclear, delegate to the `vuln-investigator`
subagent (Task tool) so its verbose dependency-graph output stays out of the main
context; only the summary returns.

## Reference files
- `references/pip.md` — pip-only solve (uv pip compile / pip-tools).
- `references/conda.md` — conda solve (mamba --dry-run --json).
- `references/hybrid.md` — the conda→freeze→pip ordered handoff. **Most likely
  place to get it wrong; read it fully for any hybrid repo.**
