# Vulnerability Remediation System — Build Brief (v1)

> **Audience:** a fresh Claude Code session on an enterprise work machine.
> **Purpose:** build v1 of an automated tool that reads Mend vulnerability issues
> from a GitHub repo, applies fixes, and opens a green, human-reviewable PR.
> This brief is the entire design context. The design was worked out in detail
> elsewhere; you don't have that conversation, so treat this document as the spec.

---

## 0. How to use this brief

Read the whole thing before writing code. Then, **before building the parser (Stage 2), stop and get the three things listed in §12 from the human** — the real Mend issue body, the Jenkins build arch, and the internal index URLs. You cannot correctly build the parser or the solve against guessed formats.

Build in the order in §11. Do **not** build the whole state machine at once. v1 is roughly one-fifth of the full diagram (§7); the rest is v2 and is explicitly deferred (§4).

**Governing principle for every decision you make here:** deterministic cores, AI at the edges, spec-driven, local-first, thin/auditable tooling over heavy frameworks. Push back on complexity that isn't earned. If a stage can be a plain script, it must be a plain script — do not invoke a model to run `docker build`. The human who owns this codebase holds this line hard; match it.

**The meta-failure mode to design against everywhere:** not a crash, but a *confident green that didn't actually fix the vuln, or didn't actually work*. Every gate in §7 exists to make the tool loudly honest about what it could **not** do, rather than to maximize how much it crams into a green PR.

---

## 1. What we're building

GitHub repos have Mend issues filed for dependency vulnerabilities. Each issue names a vulnerable package/library, a severity score, a priority, and *sometimes* a suggested fix. Vulnerabilities may be:
- **Direct** — the package is named in a manifest (`requirements.txt`, `Pipfile`, `environment.yml`, etc.), or
- **Transitive** — pulled in by a dependency; origin is sometimes hard to trace.

**Success for v1:** a single PR on a single repo that resolves as many vulnerabilities as safely possible and passes all CI checks — with a clear, honest audit trail of what was fixed, what was skipped, and why.

**The central idea:** translate each vuln into a *version floor constraint* (`pkg >= fixed_version`), accumulate the floors, and let a real resolver do resolution + conflict-checking + version selection in one solve. The resolver is the deterministic core. The model only handles the genuinely ambiguous edges (messy issue parsing, transitive-origin investigation, red-build attribution, PR prose).

---

## 2. Environment constraints (these shape everything)

- **No external network egress.** You cannot hit PyPI, OSV, conda-forge, or advisory APIs live. All resolution goes through the org's **internal Artifactory / conda channels**. Get those URLs from the human (§12).
- **Majority of repos are conda + pip hybrids**, each with a **Dockerfile**. The hybrid solve and the Docker build are therefore the *common* path, not edge cases. Design for them as the default.
- **PR builds run on Jenkins and can take ~1 hour.** Jenkins is the **final gate**, never a step in the iteration loop. All iteration happens against fast local gates.
- **Claude Code is the only approved AI interface.** No API calls, no external services. The tool is a Claude Code plugin (command + skill + one subagent) plus a plain orchestrator.
- **Fleet is 40+ repos, vulns multiple times per week**, many vulns fleet-wide (same CVE across many repos). This volume justifies building the machine — but v1 is single-repo. The fleet/campaign machinery is v2 (§4).

---

## 3. Core architecture (the spine, one page)

```
Mend issue ──► version floor (pkg >= fixed)
                     │
   accumulate floors + policy ceiling (max_bump)
                     │
        ┌────────────▼─────────────┐
        │  Tier 1 solve (seconds)  │   pip:   uv pip compile / pip-compile
        │  conda → freeze → pip    │   conda: mamba --dry-run --json
        └────────────┬─────────────┘   hybrid: conda-solve, freeze result into
                     │                          pip constraints, then pip-solve
     batch-stop loop (add candidate → solve → keep/drop)   ← inner loop, NOT checkpointed
                     │
        apply edits + REGENERATE LOCKFILE
                     │
        ┌────────────▼─────────────┐
        │  Tier 2 Docker build      │   builds the repo's real image on an
        │  (minutes, arch-matched)  │   arch matching Jenkins
        └────────────┬─────────────┘
                     │
        semver diff vs policy  ──►  flags (major-forced, no-fix, etc.)
                     │
        PR body + flag comments  ──►  push ──► open PR ──► write state ──► EXIT
                     │
        ════════════ async boundary ════════════
                     │
        reconciliation pass: poll Jenkins ──► green: report / red: attribute (hypothesis)
                     │
                  HUMAN MERGE   (never auto-merge)
```

**Hybrid solve detail (the seam you will most likely get wrong):** in an `environment.yml` with a pip section, conda installs first, then pip installs on top and can silently clobber conda-managed packages. A green conda solve + a green pip solve does **not** equal a green combined env. So: conda-solve first (`mamba --dry-run --json`), extract every resolved `name==version` into a pip `constraints.txt`, then run the pip solve with `-c constraints.txt` so pip physically cannot move a conda-managed package. This ordered handoff is the one piece of solver orchestration you own; there is no off-the-shelf tool that solves the combined graph.

---

## 4. v1 vs v2 — explicit scope

**v1 (build this):** the full single-repo path, on a **hybrid + Docker** repo, human-merge only.
- Stages 1–9 and reconciliation 10–12 (§7), for one repo, invoked once.
- Real hybrid conda→pip solve. Mandatory arch-matched Docker Tier 2.
- Honesty mechanisms in from day one: flag-emit, idempotency, async Jenkins boundary.

**v2 (design for, do NOT build yet):**
- **Fleet fan-out** — an orchestrator launching one `claude -p` per repo, each in its own git worktree, with a **concurrency governor** sized to Jenkins capacity.
- **Campaign axis** — for fleet-wide CVEs: decide the target version *once*, apply across the affected subset (each repo runs only the deterministic tail). This is what guarantees fleet consistency instead of 30 slightly-different "newest-compatible" pins. Model it on the `copier` / `libcst` / `ast-grep` campaign pattern.
- **Wave staging** — roll a fleet-wide fix out in waves (e.g. 5 repos, confirm green, next wave) so a bad fix is caught before burning 30 build-hours.
- **Advisory-mirror re-scan gate** (Stage 5 below) if an internal advisory DB becomes available.
- **Org-level flag triage queue** with an owner and SLA.

**Why this split is safe, not a compromise:** everything upstream of fan-out is independent of fan-out. v2 wraps v1's single-repo unit; it does not rewrite it — *provided* you honor the three forward-compat seams in §5.

---

## 5. The three forward-compat seams (keep v2 from being a rewrite)

Build these into v1 even though v1 never exercises them. They cost almost nothing now and prevent invasive surgery later.

1. **The single-repo flow is a headless, repo-parameterized unit from day one.** Shape it as `run(repo_path) -> outcome`. No interactive prompts, no implicit "the repo." Even though v1 calls it exactly once, v2's fan-out just calls it N times across worktrees. **This is the single most important decision.**

2. **The version decision is a separable, injectable seam.** In v1 each repo computes its own target version locally. Write "pick target version" as a function that *can accept an injected target* rather than always computing its own. v1 always computes; v2's campaign axis injects the once-decided version. Get this seam right and campaigns bolt on cleanly.

3. **Stub the forward-compat fields in the state record now.** Include `campaign_id` and `wave` in the schema, left `null` in v1. Costs nothing; saves a schema migration.

---

## 6. Directory structure

```
vuln-remediator/
├── README.md
├── CLAUDE.md                     # operational rules for Claude Code in this repo (keep lean)
├── pyproject.toml                # the deterministic core is a small installable package
├── remediator/                   # DETERMINISTIC CORE (scripts, no model)
│   ├── __init__.py
│   ├── detect.py                 # Stage 1 — filesystem probe (starter provided §13)
│   ├── state.py                  # state record schema + read/write (starter provided §13)
│   ├── parse_issues.py           # Stage 2 support — structured record + name normalization
│   ├── normalize.py              # package-name canonicalization (own test fixtures)
│   ├── solve_pip.py              # uv pip compile / pip-compile wrapper
│   ├── solve_conda.py            # mamba --dry-run --json wrapper
│   ├── solve_hybrid.py           # conda→freeze→pip ordered handoff
│   ├── lockfile.py               # regenerate poetry.lock / Pipfile.lock / conda-lock
│   ├── policy.py                 # read version-policy.yml, apply ceiling, semver diff
│   ├── docker_gate.py            # Tier 2 arch-matched build
│   ├── gh.py                     # gh CLI wrappers: read issues, open PR, query existing PRs
│   └── reconcile.py              # poll Jenkins, staleness check, attribution input
├── tests/
│   ├── fixtures/                 # real Mend issue bodies, sample manifests/lockfiles
│   ├── test_detect.py
│   ├── test_normalize.py         # PyYAML/pyyaml/yaml, opencv-python/cv2, pytorch/torch...
│   ├── test_solve_hybrid.py      # the highest-value tests in the system
│   └── test_policy.py
├── config/
│   ├── version-policy.yml        # CURATED RULES (human-edited, rarely) — see §8
│   └── repo-overrides.yml        # EXCEPTIONS ONLY (detection ambiguity, local test cmd)
└── .claude/
    ├── commands/
    │   └── remediate-vulns.md    # slash-command entry point
    ├── skills/
    │   └── remediate/
    │       ├── SKILL.md          # the remediation playbook (procedure) — see §10
    │       └── references/       # per-manager detail: pip.md, conda.md, hybrid.md
    └── agents/
        └── vuln-investigator.md  # subagent for hard-transitive origin hunts (§9)
```

**Config lives in two files by owner and cadence** (do not merge them):
- `version-policy.yml` — human-curated *risk rules*, edited thoughtfully and rarely.
- `repo-overrides.yml` — *only exceptions*: where detection is ambiguous/wrong, or the local test command. Should trend toward **empty** across a conformant fleet. A repo needing overrides is a conformance smell, not a permanent entry.

**Repo facts are detected, not declared.** pip/conda/hybrid, manifest paths, lockfile presence — all discovered at runtime by `detect.py`. Detected facts can't drift; declared ones do. Detection output is written into the state record as *provenance* (an output to audit), never maintained by hand as input.

---

## 7. The stage state machine

Each stage: **type** (script / model / human), **in → out** (state fields), **gate** on its exit boundary, and **v1/v2**. Put a `claude -p` boundary (a checkpoint) only where at least one is true: expensive work precedes it, a fallible external wait follows, a model↔script handoff occurs, or a human/flag boundary sits there. Never checkpoint inner-loop iterations.

### Build pass

**1. Detect** · *script* · v1
`repo_path` → `{manager, manifests[], lockfile?, is_scientific}`
No gate. Starter code in §13.

**2. Parse issues** · *model (cheap model ok)* · v1
`gh issue list` → `[{pkg_canonical, floor_version, has_fix, priority}]`
⟶ **Gate — name normalization:** canonicalize Mend's package name against actual manifest tokens (`PyYAML`↔`pyyaml`↔import `yaml`; `opencv-python`↔`cv2`; conda `pytorch`↔pip `torch`). In hybrid repos the same logical package may be spelled differently in each layer. A package that can't be matched becomes a **flag**, never a silent skip. This module owns test fixtures.

**3. Compose batch + Tier 1 solve** · *script; model only on ambiguity* · v1
parsed issues + `version-policy.yml` → `{batch[], dropped[], solved_pins}`
Contains the **batch-stop inner loop** (add candidate → solve → keep/drop), which runs in seconds and is **not** checkpointed. Stop adding to a batch when: the next candidate causes a solve conflict; it crosses a semver-tier boundary (patch/minor/major don't mix); or a size cap is hit (keep batches diagnosable). Major bumps never join a batch — they isolate.
⟶ **Gate — policy ceiling:** apply `max_bump` as a constraint ceiling so the resolver *cannot* pick a forbidden major. Conflicts → `dropped[]` with recorded reason.

**4. Apply + regenerate lockfile** · *script* · v1
`solved_pins` → edited manifest(s) + regenerated lock
⟶ **Gate — lockfile freshness (HIGH PRIORITY PITFALL):** if the repo installs from a lock (`poetry.lock`, `Pipfile.lock`, `conda-lock.yml`), editing the manifest alone leaves the lock stale and Jenkins builds the *old vulnerable* thing — a green build that fixed nothing. Regenerate the lock as part of the change; run the later semver diff against the **resolved lock**, not the manifest. If a lock exists and wasn't regenerated, hard-stop.

**5. Re-scan resolved set** · *script* · **v2 (open in v1 — name the choice)**
regenerated lock → `{clean | introduced_vulns[]}`
⟶ **Gate — didn't-remediate-into-a-vuln:** the resolver's "newest-compatible within ceiling" pick can itself carry a known vuln. Closing this needs an internal advisory mirror to scan against (no egress). **In v1 this gate is explicitly OPEN:** you accept that Mend catches any regression on its *next* scan cycle. Document this openly in the PR body and README. Do not pretend it's closed.

**6. Tier 2 Docker build** · *script* · v1 (MANDATORY for hybrid)
edited repo → `{green | build_log}`
⟶ **Gate — build fidelity:** this is the high-fidelity local proxy for Jenkins and the only thing that faithfully reproduces conda-then-pip ordering (the clobber risk). **Must run on an arch matching Jenkins** (x86, not the dev laptop) — binary-wheel/conda-build mismatch bites hardest on the scientific stack (numpy/scipy/torch/pandas), which is the majority here. Treat `is_scientific` repos as a stricter tier.

**7. Semver diff / policy check** · *script* · v1
old lock vs new lock → `{within_policy | violations[]}`
⟶ **Gate — max_bump enforcement:** catches a major bump *forced transitively* (package A's only vuln-clearing version drags in B 3.x) that the ceiling on A wouldn't catch. Violation → flag or drop per `on_violation`.

**8. Write PR body + flag comments** · *model* · v1
full accumulated state → PR text + issue comments
No gate; this is the **honesty surface**. Render `dropped[]`, blocked-on-mirror cases, the open Stage-5 caveat, and (later) attribution *hypotheses* into human-readable form.

**9. Push + open PR + write state** · *script* · v1
→ `{branch, pr#, sha, batch, rationale, campaign_id:null, wave:null}`
⟶ **Gate — idempotency:** Mend reopens issues and you re-run. Before creating a PR, **query GitHub for open remediation PRs matching the vuln set** (not just the branch name). Treat local state as a cache, not source of truth — a crash between push and state-write can orphan a PR. **This is the async boundary: the session records state and exits here.**

### Reconciliation pass (separate resumable process)

**10. Poll Jenkins** · *script* · v1
⟶ **Gate — base staleness:** active repos move `main` during the ~1h build; green arrives against a base that no longer exists. Bounded rebase-retry, then flag (don't chase a moving base forever).

**11. Attribution** · *model, on red only* · v1
build log + `batch` + `rationale` → suspect member, presented as **hypothesis, never fact**. Do not bisect by pushing repeatedly (the hour-trap). Pull logs, reason, drop the suspect locally, re-run local gates, push once. Small single-tier batches keep the suspect list short.

**12. Merge-or-report** · *human* · v1 — **never auto-merge.** Green CI is necessary, not sufficient. 20+ data scientists whose environments changed will forgive a reviewed PR far faster than an unreviewed merge.

### Flag branches (all route to one queue)
no-fix vuln · blocked-on-mirror · structural conda→pip move · major-only fix · unmatched package name. In v1, emitting the flag is required; the *triage owner + SLA* is a v2 org process. Without the flag mechanism, the tool trains itself to hide its failures.

---

## 8. `version-policy.yml` shape

```yaml
version_policy:
  max_bump: minor          # patch | minor | major  (the ceiling)
  overrides:
    numpy: patch           # per-package stricter caps for fragile packages
    torch: patch
    scipy: patch
  on_violation: flag       # flag | drop | fail
```

Notes: semver is a promise packages don't always keep; a "minor" can break you, and the scientific stack barely does semver. The `overrides` map is where hard-won per-package knowledge lives, which is why it's editable config, not baked-in logic. The batch tiers (patch = batch freely; minor = batch but lean on local tests; major = isolate/flag) fall out of this same config.

---

## 9. Agents / subagents — what to define, what not

- **Define** `.claude/agents/vuln-investigator.md` — a subagent for the hard-transitive origin hunt (`pipdeptree --reverse --packages <pkg>` for the pip layer; check the conda graph too, since a transitive can be pulled by a conda parent, a pip parent, or both). Its verbose graph output stays in its own context; only the summary returns. Restrict its tools; a cheaper model is fine for it.
- **Do NOT** bake agent-spawning into the SKILL.md. The skill is what a subagent *runs*, not something that spawns agents. Keep the skill runnable standalone on one repo.
- **Do NOT** model the fleet fan-out as a Claude agent. In v2 it's a plain orchestrator process launching `claude -p` per worktree — process orchestration, not an agent.

Note on nesting: recent Claude Code versions allow a subagent to spawn its own subagents, but v1 doesn't need nesting (the fleet loop is external). Confirm your installed version's behavior before relying on any subagent feature; don't assume.

---

## 10. Packaging as a Claude Code plugin/skill

Structure the remediation logic as a **skill** (`.claude/skills/remediate/SKILL.md`) with a slash-command entry point (`.claude/commands/remediate-vulns.md`). Follow current skill conventions:

- **SKILL.md frontmatter** needs `name` and `description`. The `description` is the trigger — make it specific and slightly "pushy" about when to use it (Claude tends to under-trigger skills).
- **Progressive disclosure:** keep the SKILL.md body under ~500 lines. Put per-manager detail in `references/pip.md`, `references/conda.md`, `references/hybrid.md`; the skill reads only the relevant one based on `detect.py` output. This "organize by variant" pattern fits the pip/conda/hybrid split exactly.
- The SKILL.md contains the **procedure** (the stage sequence, the batch-stop loop, the gate checks, the config-read points). It does **not** contain the policy values (those are `version-policy.yml`) or agent-spawning.

The skill shells out to the deterministic `remediator/` package and to `gh`, `uv`/`pip-compile`, `mamba`, and `docker`. Keep the model's job to the four judgment stages (2, 8, 11, and ambiguity in 3); everything else is scripts the skill calls.

---

## 11. Build order (do not skip)

1. **Slice A — plumbing, on ONE pip-only repo (internal stepping stone):** Stages 1–4, 7, 8, 9. Parse → normalize → solve → lockfile → PR, human-merge. Proves the deterministic seam cheaply. State out loud that this does **not** yet prove the real (hybrid) solver.
2. **Slice B — representativeness, on ONE hybrid repo:** add the conda→pip freeze (`solve_hybrid.py`) and the **mandatory arch-matched Docker Tier 2**. This is the slice that proves the system works on the *actual* fleet, and where the real risk lives. **Slice B completion = v1 done.** Do not jump from A to anything fleet-wide without B.
3. **(v2) Slice C — one campaign on ~5 repos with wave staging + governor.** Not part of v1.

Before Slice A, spend ~1 hour with `gh` querying the real fleet to confirm the **fleet-wide vs repo-specific vuln ratio** and per-CVE affected-subset size. That ratio decides whether v2 builds the campaign axis or the sweep axis first. Cheap to learn; don't skip it, but it does not block v1.

---

## 12. What you MUST get from the human before building the parser

1. **A real Mend issue body** (copy/paste). You cannot build `parse_issues.py` or `normalize.py` against a guessed format. Save it to `tests/fixtures/`.
2. **The Jenkins build arch** (almost certainly x86 manylinux) and, ideally, the base image, so `docker_gate.py` builds on a matching arch.
3. **Internal index URLs** — Artifactory PyPI mirror (`UV_INDEX_URL` / pip index) and the conda channel(s). All solves must point at these; nothing resolves against public indices.

Also confirm (affects scope, not blocking):
4. Whether an **internal advisory/vuln database** exists to scan against. If yes, Stage 5 can be built in v1; if no, Stage 5 stays open and that's documented.
5. Which repos use **lockfiles** and of what kind — decides how much of `lockfile.py` is needed for the first real repo.

---

## 13. Starter artifacts (env-independent — safe to write now)

These two need nothing from the private environment. Write them to disk first; they de-risk the rest.

### 13a. `remediator/detect.py` — Stage 1 probe

```python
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
    # Look for a `- pip:` block under dependencies without a YAML parser dep.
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
```

### 13b. `remediator/state.py` — state record schema

```python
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
    # Rationale carried across the async boundary for later attribution:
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
```

---

## 14. Definition of done for v1

- On one **hybrid + Docker** repo, `run(repo_path)` produces a single PR that: clears as many vulns as safely possible; regenerates the lockfile; passes an **arch-matched local Docker build**; stays within the policy ceiling; and carries a PR body that honestly lists what was fixed, dropped (with reasons), and flagged.
- Jenkins goes green on that PR without hand-editing.
- Re-running on the same repo is idempotent (no duplicate PR).
- Every hard case (no-fix, unmatched name, blocked-on-mirror, major-forced) produces a **flag**, not a silent skip.
- A human merges. Nothing auto-merges.

## 15. Anti-goals (do not do these)

- Do **not** auto-merge, ever.
- Do **not** use Jenkins as the iteration signal (make change → wait 1h → repeat). Iterate on the local gates; push once.
- Do **not** bisect red builds by pushing repeatedly.
- Do **not** put repo facts (paths, manager, Jenkins commands) in `version-policy.yml` — detect them.
- Do **not** encode Jenkins pipeline internals into config; the Docker build reproduces the env.
- Do **not** build the fleet loop, campaigns, or wave staging in v1.
- Do **not** invoke a model for deterministic stages.
- Do **not** present red-build attribution as fact — it's a hypothesis for a human.
- Do **not** let the clean checkpoint diagram convince you the correctness gates (lockfile freshness, re-scan, arch fidelity) are handled — they are separate and must be built explicitly.
```
