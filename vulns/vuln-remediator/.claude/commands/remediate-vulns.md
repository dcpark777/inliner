---
description: Read Mend vulnerability issues on a repo, apply safe fixes, and open one green human-reviewable PR (v1, single repo).
argument-hint: [repo-path] (defaults to current directory)
allowed-tools: Bash, Read, Edit, Write, Grep, Glob, Task
---

# /remediate-vulns

Run the v1 single-repo remediation flow on `$ARGUMENTS` (default: the current
directory). This is the headless `run(repo_path)` unit — no interactive
prompts, no auto-merge. Follow the stages in order, honor every gate, and stop
at the async boundary (Stage 9). The full spec is
`VULN_REMEDIATION_BUILD_BRIEF.md`; the operational rules are in `CLAUDE.md`.

**First, read `.claude/skills/remediate/SKILL.md`** and load the per-manager
reference for the detected manager before touching any files.

## Pre-flight (abort with a clear message if unmet)

- Confirm `remediator/` core is importable and `pytest` is green. If the core
  isn't built yet, say so and stop — this command runs the pipeline, it does
  not build it.
- Confirm the internal index URLs are configured (pip mirror + conda channels).
  Nothing resolves against public indices.
- Confirm a real Mend issue fixture exists so the parser is validated. If the
  Mend format has never been seen, stop and ask the human for a sample.

## Stages (v1)

1. **Detect** — `python -m remediator.detect $ARGUMENTS`. Record the result;
   it drives everything. `manager == "unknown"` → flag and stop.
2. **Parse issues** — read open Mend issues via `remediator/gh.py`; produce
   structured records. Normalize each package name against the actual manifest
   tokens (`remediator/normalize.py`). An unmatched name → **flag**, not a skip.
3. **Compose batch + Tier 1 solve** — accumulate floors, apply the policy
   ceiling from `config/version-policy.yml`, run the fast solve
   (`solve_pip` / `solve_conda` / `solve_hybrid` per detected manager). Run the
   batch-stop loop *in memory* (add candidate → solve → keep/drop); do NOT
   spawn a fresh call per candidate. Keep tiers unmixed; majors isolate.
   Conflicts → `dropped[]` with a recorded reason.
4. **Apply + regenerate lockfile** — edit manifest(s), then regenerate any
   lockfile (`remediator/lockfile.py`). **Gate:** if a lock exists and wasn't
   regenerated, hard-stop — a stale lock means a green build that fixed nothing.
5. *(Re-scan — OPEN in v1.)* If an internal advisory mirror is configured, scan
   the resolved set for introduced vulns. If not, note in the PR body that this
   gate is open and Mend catches regressions next cycle. Do not fake it.
6. **Tier 2 Docker build** — `remediator/docker_gate.py`, on an **arch matching
   Jenkins**. Mandatory for hybrid repos and stricter for `is_scientific` ones.
   Red build here → diagnose locally, drop the suspect, re-solve. Do not push.
7. **Semver diff / policy check** — diff old vs new **resolved lock**; classify
   each delta. A transitively-forced major → flag or drop per `on_violation`.
8. **Write PR body + flag comments** — this is the honesty surface. List what
   was fixed, what was dropped (with reasons), what was flagged, and any open
   gate (e.g. Stage 5). Add explanatory comments on the relevant Mend issues.
9. **Push + open PR + write state** — before creating a PR, query GitHub for an
   open remediation PR matching the **vuln set** (idempotency; local state is a
   cache). Then push the branch, open the PR, write the state record via
   `remediator/state.py`, and **exit**. This is the async boundary — do not
   wait for Jenkins in this session.

## After the async boundary (separate `/reconcile` run, not here)

Jenkins polling, base-staleness rebase-retry, and red-build attribution
(a *hypothesis*) happen in the reconciliation pass. A human reviews and merges.
**Never auto-merge from this command.**

## Investigation

For a transitive whose origin is unclear, delegate to the `vuln-investigator`
subagent (Task tool) so its verbose dependency-graph output stays out of this
context; only the summary returns.

## Report at the end

Summarize: batch contents and tier, vulns fixed / dropped / flagged (with
reasons), local Docker result, PR number, and any open gate — then stop. The
human decides on merge.
