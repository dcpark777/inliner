"""Package-name canonicalization and matching.

Env-independent. Mend, manifests, conda, and pip all spell the "same" logical
package differently. Getting this wrong means editing the wrong manifest line or
concluding "not present" and skipping a real vuln. This module owns that mapping
and is heavily tested (`tests/test_normalize.py`).

Two layers:
  1. PEP 503 normalization: lowercase, collapse runs of - _ . into a single -.
     This alone handles PyYAML/pyyaml, Flask-Cors/flask_cors, etc.
  2. A curated alias table for cases normalization can't reach: import-name vs
     distribution-name (cv2 vs opencv-python), and conda vs pip naming
     (pytorch vs torch). Extend this table as the fleet surfaces new cases;
     an unmatched name is a FLAG, never a silent skip.
"""
from __future__ import annotations
import re

# --- Layer 2: curated aliases -------------------------------------------------
# Map any known spelling -> canonical *pip distribution* name (already PEP503).
# Keys are stored pre-normalized so lookups are normalization-insensitive.
_RAW_ALIASES: dict[str, str] = {
    # import-name  ->  distribution-name
    "cv2": "opencv-python",
    "yaml": "pyyaml",
    "PIL": "pillow",
    "sklearn": "scikit-learn",
    "bs4": "beautifulsoup4",
    "dateutil": "python-dateutil",
    "dotenv": "python-dotenv",
    "OpenSSL": "pyopenssl",
    "google.protobuf": "protobuf",
    # conda-name  ->  pip distribution-name
    "pytorch": "torch",
    "tensorflow-gpu": "tensorflow",
    "faiss": "faiss-cpu",
    "pytables": "tables",
}


def canonical(name: str) -> str:
    """Return the canonical distribution name for any spelling.

    Applies the alias table first (normalization-insensitive), then PEP 503
    normalization. Idempotent.
    """
    if name is None:
        raise ValueError("name must not be None")
    pep = _pep503(name)
    if pep in _ALIASES:
        return _ALIASES[pep]
    return pep


def _pep503(name: str) -> str:
    """PEP 503 normalization: lowercase; runs of -_. collapse to single -."""
    return re.sub(r"[-_.]+", "-", name.strip().lower())


# Pre-normalize alias keys once at import.
_ALIASES: dict[str, str] = {_pep503(k): _pep503(v) for k, v in _RAW_ALIASES.items()}


def matches(mend_name: str, manifest_token: str) -> bool:
    """True if a Mend package name refers to the same package as a manifest token."""
    return canonical(mend_name) == canonical(manifest_token)


def find_in_manifest(mend_name: str, manifest_tokens: list[str]) -> str | None:
    """Return the manifest token matching `mend_name`, or None if unmatched.

    None is the signal to emit a name-normalization FLAG, not to skip silently.
    """
    target = canonical(mend_name)
    for tok in manifest_tokens:
        if canonical(tok) == target:
            return tok
    return None


def register_alias(spelling: str, distribution: str) -> None:
    """Add an alias at runtime (e.g. when the fleet surfaces a new case)."""
    _ALIASES[_pep503(spelling)] = _pep503(distribution)
