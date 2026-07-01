# pip-only solve

Manager `pip`. One solve does resolution + conflict-checking + version pick.

## Solver
Preferred: `uv pip compile` (fast) pointed at the internal index.
Fallback: `pip-compile` (pip-tools) or `pip install --dry-run --report report.json`.

Wire via `remediator/solve_pip.solve(constraints, index_url, extra_index_urls)`.
Confirm the exact index env var/flag (e.g. `UV_INDEX_URL`) and output shape
against the real environment before trusting the wrapper.

## Constraints handed to the solver
For each in-scope vuln: a floor `pkg>=floor` and the policy ceiling from
`policy.ceiling_for(current, effective_max_bump)` (e.g. `<2`). Accumulate the
whole batch into one constraint set; the solve is the conflict check.

## Outcomes
- Solve OK → resolved pins → Stage 4.
- Conflict → drop the offending candidate (batch-stop loop) with a recorded
  reason, or flag if it cannot be satisfied at all.

## Lockfile
If `requirements.txt` is compiled from a `.in` (pip-tools) or a `poetry.lock` /
`Pipfile.lock` exists, regenerate it (Stage 4). Diff the RESOLVED lock in Stage 7.
