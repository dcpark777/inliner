# conda-only solve

Manager `conda`. Solve against the org's internal channels.

## Solver
`mamba create --dry-run --json` (use mamba, not conda — the solve is the slow
part). Wire via `remediator/solve_conda.solve(spec, channels)`. Confirm channel
flags and the JSON shape in the real env.

## Constraints
Express each floor as a conda spec (`pkg>=floor`) and the policy ceiling
(`pkg<ceiling`). conda's version syntax differs from pip's — keep the translation
in the wrapper, not in prose.

## Outcomes
Same as pip: OK → pins → Stage 4; conflict → drop-with-reason or flag.

## Lockfile
If `conda-lock.yml` exists, regenerate with `conda-lock` against internal
channels (Stage 4). Diff resolved pins in Stage 7.

## Note
A conda-managed vuln whose fix exists only on PyPI (not your channels) is a
STRUCTURAL change (move to a pip section) — that is a **flag for a human**, never
something the skill does silently.
