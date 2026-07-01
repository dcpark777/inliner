# vuln-remediator

Reads Mend vulnerability issues from a GitHub repo, translates each into a
version-floor constraint, solves with a real resolver under policy ceilings,
validates locally, and opens **one green, human-reviewable PR**. Single-repo
(v1). Fleet fan-out and campaigns are v2.

Design source of truth: **`VULN_REMEDIATION_BUILD_BRIEF.md`**. Operational
rules: **`CLAUDE.md`**. Read both before building further.

## Build status

**Fully built + tested (env-independent):**
- `remediator/detect.py` — Stage 1 filesystem probe
- `remediator/state.py` — per-repo state record (with v2 forward-compat stubs)
- `remediator/normalize.py` — package-name canonicalization + alias table
- `remediator/policy.py` — semver classification, ceilings, resolved-diff checks
- `remediator/gh.py` — GitHub CLI wrappers + idempotency (vuln-set marker)
- `config/version-policy.yml`, `config/repo-overrides.yml`
- `.claude/` — skill (`remediate`), per-manager references, `vuln-investigator`
  subagent, `remediate-vulns` command
- `tests/` — 19 passing tests (detect, normalize, policy)

**Interface contract only — implement against the real environment:**
- `remediator/parse_issues.py` — needs a real **Mend issue body**
- `remediator/solve_pip.py` / `solve_conda.py` / `solve_hybrid.py` — need the
  internal **index/channel URLs** (`freeze_conda_pins` in solve_hybrid is done)
- `remediator/lockfile.py` — needs to know which **lock tools** the fleet uses
- `remediator/docker_gate.py` — needs the **Jenkins build arch**
- `remediator/reconcile.py` — needs how **Jenkins status** surfaces on PRs

Each stub raises `NotImplementedError` with a note on exactly what env fact it
needs — no guessed behavior (guessing is the failure mode the design guards).

## Get from the human before implementing the stubs
1. A real Mend issue body → `tests/fixtures/`
2. Jenkins build arch (+ base image if possible)
3. Internal pip index + conda channel URLs
4. (optional) whether an internal advisory DB exists (Stage 5)
5. which repos use lockfiles, of which kind

## Quick start
```bash
pip install -e ".[dev]"        # packaging, pyyaml, pytest
pytest                         # 19 green (the env-independent core)
python -m remediator.detect /path/to/some/repo
```

## Build order
1. **Slice A** — plumbing on one pip-only repo (stages 1–4, 7, 8, 9).
2. **Slice B** — hybrid solve + arch-matched Docker Tier 2. **Slice B = v1 done.**
3. **(v2)** fleet fan-out, campaigns, wave staging.

## Deploying & running on a target repo
The `.claude/` skill, command, and subagent live here, but the tool runs from
*inside a target model repo*. To make it available there:
1. `pip install -e .` (so `import remediator` works anywhere; fine with no egress).
2. Install the `.claude/` pieces at the user level (`~/.claude/skills`,
   `~/.claude/commands`, `~/.claude/agents`) — or later as a Claude Code plugin.
Then `cd <target-repo> && claude` and run `/remediate-vulns` (defaults to cwd).
It opens one PR and stops at the async boundary; a human reviews and merges.
See `START_HERE.md` for exact commands. The build must keep this invocation
working — including resolving where `version-policy.yml` is read from when the
skill runs outside this repo (fleet default + optional per-repo overlay).

## Non-negotiables
Never auto-merge. Jenkins is the final gate, not the iteration signal. Detect
repo facts, don't declare them. Every hard case emits a flag, never a silent
skip. See `CLAUDE.md`.
