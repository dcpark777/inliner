# START HERE

This repo is a **tool** that remediates dependency vulnerabilities on your model
repos. You are about to build it with a fresh Claude Code session. Everything the
session needs is already in this folder:

- `VULN_REMEDIATION_BUILD_BRIEF.md` — the full design (source of truth)
- `CLAUDE.md` — operational rules (auto-loaded by Claude Code)
- `README.md` — what's already built vs. what needs your environment
- `remediator/` — the deterministic core (5 modules built + tested, 6 stubs)
- `.claude/` — the skill, per-manager references, investigator subagent, command
- `tests/` — 19 passing tests for the built modules

## 1. Unzip

Put it wherever you keep repos, e.g.:

```bash
tar -xzf vuln-remediator.tar.gz -C ~/repos
cd ~/repos/vuln-remediator
git init && git add -A && git commit -m "scaffold: vuln-remediator v1"
```

## 2. Start the Claude Code session

Start it **from inside `vuln-remediator/`** so `CLAUDE.md` and the `.claude/`
skill, command, and subagent are all picked up:

```bash
cd ~/repos/vuln-remediator
claude
```

## 3. Paste this as your first message

```
You're building the tool described in this repo. Do this in order, and do NOT
start writing implementation code until step 4.

1. Read VULN_REMEDIATION_BUILD_BRIEF.md (the design source of truth), then
   CLAUDE.md (the hard rules), then README.md (build status). The brief already
   encodes a long design process — treat it as settled unless you find a real
   contradiction, in which case raise it rather than silently diverging.

2. Confirm the built core works: `pip install -e ".[dev]"` then `pytest`.
   You should see 19 passing tests. If not, fix that before anything else.

3. Tell me back, briefly: the v1 scope, the Slice A -> Slice B build order, the
   deterministic-core-vs-model-edges split, and which modules are built vs. which
   are interface-only stubs. This is to confirm you've absorbed the design — keep
   it short. Then STOP and wait for me.

4. The first real task is implementing remediator/parse_issues.py. It has no
   implementation on purpose: it must be built against a REAL Mend issue body,
   not a guessed format. Ask me to paste a real Mend issue; I'll save it to
   tests/fixtures/. Only then write the parser, with table-driven tests, before
   wiring it into anything.

5. Keep "runnable on an arbitrary target repo" as an acceptance criterion, not an
   afterthought. The skill/command run from INSIDE a target model repo (not from
   this tooling repo), with the remediator package pip-installed and the .claude/
   pieces on the user-level path — see START_HERE.md "Running it on a target repo".
   During Slice A, settle how the skill resolves version-policy.yml when running
   from a target repo (a fleet-default path + optional per-repo overlay). Keep it
   simple; do not build a config framework.

Hold the ethos throughout: deterministic cores, model only at the four judgment
edges, thin and auditable over clever, flag-don't-force-and-don't-silently-skip,
never auto-merge, and Jenkins is the final gate not the iteration signal. Push
back on complexity that isn't earned — including anything I ask for that violates
the above.
```

## Running it on a target repo (once built)

The steps above build the tool *in this repo*. To actually remediate a model
repo, the tool has to be visible to a Claude Code session scoped to **that**
repo. v1 runs **one target repo at a time**, and **you review and merge** — it
never auto-merges. The fleet loop (`claude -p` per repo) is v2.

Two things must be in place first:

1. **Make the `remediator` package importable** (editable local install works
   with no egress):
   ```bash
   pip install -e ~/repos/vuln-remediator
   ```

2. **Make the skill, command, and subagent visible in any repo** by installing
   them at the user level (so you don't commit tool files into your model repos):
   ```bash
   mkdir -p ~/.claude/skills ~/.claude/commands ~/.claude/agents
   cp -r ~/repos/vuln-remediator/.claude/skills/remediate ~/.claude/skills/
   cp ~/repos/vuln-remediator/.claude/commands/remediate-vulns.md ~/.claude/commands/
   cp ~/repos/vuln-remediator/.claude/agents/vuln-investigator.md ~/.claude/agents/
   ```
   (Later, package these as a Claude Code **plugin** for a clean fleet-wide
   install — that's the v2 deployment path.)

Then, per target repo:
```bash
cd ~/repos/<some-model-repo>
claude
```
and in that session:
```
/remediate-vulns
```
The command defaults to the current directory, so it operates on the repo you're
in. It runs the stages, opens **one** PR, writes the state record, and stops at
the async boundary. Jenkins runs the PR; you review and merge; a separate
reconciliation run checks the result later.

**Two caveats the build session must resolve:**
- **Sequencing:** this only works end-to-end once the env-dependent stubs are
  implemented (at minimum `parse_issues.py`, plus the solver / lockfile / Docker
  gate for that repo's manager). Until then a run stops at the first
  `NotImplementedError` — that's honest behavior, not a bug.
- **Policy path:** `version-policy.yml` lives in this tooling repo. When the skill
  runs from a *target* repo it must know where to load policy from. Have the build
  session settle this during Slice A — e.g. a fleet default at
  `~/.config/vuln-remediator/version-policy.yml` with an optional per-repo overlay
  read from the target repo. Keep it simple; don't build a config framework.

## What to have ready for the session

The build stalls without these; gather what you can before starting:

1. **A real Mend issue body** (blocks the parser — step 4 above). Most important.
2. **Jenkins build arch** (x86 almost certainly) + base image if handy — for the
   Docker Tier 2 gate.
3. **Internal index URLs** — the pip/Artifactory index and conda channel(s).
   Every solve points at these; nothing resolves against public indices.
4. *(optional)* whether an internal advisory/vuln DB exists — decides whether the
   Stage 5 re-scan gate is built now or left explicitly open.
5. *(optional)* which repos use lockfiles, of which kind (poetry / pipenv /
   conda-lock) — decides how much of `lockfile.py` the first real repo needs.

Only #1 blocks the immediate first task. The rest unblock the stub modules as
their answers arrive; the session can build in that order.
```
