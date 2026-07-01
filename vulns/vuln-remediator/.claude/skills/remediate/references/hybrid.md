# hybrid conda+pip solve  (READ FULLY — most error-prone seam)

Manager `hybrid`: an `environment.yml` with a pip section (or both manifests).
conda installs first, then pip installs ON TOP and can silently clobber
conda-managed packages. **A green conda solve + a green pip solve is NOT a green
combined env.** Solve the two layers as one ordered pipeline.

## Ordered procedure  (remediator/solve_hybrid.py)
1. `solve_conda.solve(conda_spec, channels)` → conda pins.
2. `solve_hybrid.freeze_conda_pins(conda_pins)` → pip constraint lines
   (`name==version`). This is the deterministic core of the seam and is already
   implemented.
3. `solve_pip.solve(pip_floors + ceilings, index_url, extra=[frozen_constraints])`
   with the frozen conda pins passed as constraints (`-c`), so pip **physically
   cannot move** a conda-managed package.

Either the pip layer solves within those pins (real green) or it errors on the
exact cross-layer conflict — caught at Tier 1 in seconds, not an hour into Jenkins.

## Which layer owns a package?
A vuln may live in the conda layer, the pip layer, or both, and may be spelled
differently in each (`pytorch` vs `torch`). Use `normalize.canonical` on both
layers' tokens before deciding. Reverse-dep tracing must check BOTH graphs
(`pipdeptree --reverse` sees only pip).

## Structural flag
A conda-managed package whose fix exists only on PyPI requires moving it from the
conda layer to the pip section — a manifest restructure. **Flag for a human;
never do it silently.**

## Tier 2 is close to mandatory here
Building the real image is the only faithful reproduction of conda-then-pip
ordering. For any surviving hybrid batch, run the arch-matched Docker build
before push.
