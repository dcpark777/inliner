# CLAUDE.md — vuln-remediator

Operational rules for Claude Code working in this repo. Keep this file lean:
it is copied into every spawned subagent's context, so it holds *rules*, not
documentation. The full design spec is `VULN_REMEDIATION_BUILD_BRIEF.md` —
that is the source of truth; read it before building.

## What this repo is

An automated tool that reads Mend vulnerability issues from a GitHub repo,
translates each into a version-floor constraint, solves with a real resolver,
validates locally, and opens a **green, human-reviewable PR**. v1 is
single-repo. Fleet fan-out and campaigns are v2 — do not build them yet.

## Engineering philosophy (hold this line)

Deterministic cores, AI at the edges, spec-driven, local-first, thin and
auditable over heavy frameworks. Push back on complexity that isn't earned.
If a stage can be a plain script, it MUST be a plain script. The model is
invoked only at the four judgment edges: issue parsing, PR/flag prose,
red-build attribution, and genuine solver ambiguity. Everything else is code.

## Hard rules (do not violate)

- **Never auto-merge.** Green CI is necessary, not sufficient. A human merges.
- **Jenkins is the final gate, never the iteration signal.** Iterate on the
  local gates (Tier 1 solve = seconds, Tier 2 Docker = minutes). Push once.
- **Never bisect a red build by pushing repeatedly.** Pull logs, reason, drop
  the suspect locally, re-run local gates, push once.
- **Detect repo facts; never declare them.** manager / paths / lockfiles come
  from `remediator/detect.py` at runtime. Detected facts can't drift.
- **Config is split by owner:** `config/version-policy.yml` = curated risk
  rules (human-edited, rare). `config/repo-overrides.yml` = exceptions only,
  trends toward empty. Never put repo facts or Jenkins internals in either.
- **Every hard case emits a flag, never a silent skip** (no-fix, unmatched
  package name, blocked-on-mirror, transitively-forced major).
- **Regenerate the lockfile** whenever a manifest changes; run the semver diff
  against the resolved lock, not the manifest. A stale lock = a green build
  that fixed nothing.
- **Docker Tier 2 runs on an arch matching Jenkins** (x86), not the dev laptop.
- **Red-build attribution is a hypothesis for a human, never presented as fact.**

## The failure mode to design against

Not a crash — a *confident green that didn't actually fix the vuln or didn't
actually work*. Every gate exists to make the tool loudly honest about what it
could NOT do, not to maximize what it crams into a green PR.

## Build discipline

- **v1 = single repo, hybrid + Docker, human-merge.** Definition of done is in
  the brief §14.
- Build order: **Slice A** (plumbing on one pip-only repo, internal stepping
  stone) → **Slice B** (hybrid solve + arch-matched Docker; Slice B = v1 done).
  Do not jump from A to anything fleet-wide.
- The single-repo flow is a headless `run(repo_path) -> outcome` unit from day
  one — no interactive prompts. v2 fan-out just calls it N times.
- Keep the version-decision function injectable (v1 computes locally; v2
  campaigns inject). Keep `campaign_id` / `wave` stubbed-null in state.

## Layout

- `remediator/` — deterministic core (scripts, no model). Start from the
  provided `detect.py` and `state.py`.
- `.claude/skills/remediate/SKILL.md` — the procedure (stage sequence, batch
  loop, gates). Per-manager detail in `references/{pip,conda,hybrid}.md`.
- `.claude/commands/remediate-vulns.md` — slash-command entry point.
- `.claude/agents/vuln-investigator.md` — subagent for hard-transitive hunts.
- `config/` — the two policy files. `tests/fixtures/` — real Mend issue bodies.

## Running the core

- Tests: `pytest` (the highest-value tests are `test_normalize.py` and
  `test_solve_hybrid.py`).
- Probe a repo: `python -m remediator.detect /path/to/repo`.
- All solves point at the internal Artifactory / conda channels — never public
  indices (no external egress).

## Before building the parser — get from the human

1. A real Mend issue body (→ `tests/fixtures/`).
2. The Jenkins build arch (and base image if possible).
3. Internal index URLs (pip mirror + conda channels).

Do not build `parse_issues.py` / `normalize.py` against a guessed Mend format.
