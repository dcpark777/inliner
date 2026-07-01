"""Deterministic core for the vulnerability remediation tool.

Fully built + tested (env-independent): detect, state, normalize, policy, gh.
Interface contracts only (env-dependent): parse_issues, solve_pip, solve_conda,
solve_hybrid, lockfile, docker_gate, reconcile.
"""
__version__ = "0.1.0"
