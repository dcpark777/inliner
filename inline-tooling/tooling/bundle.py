"""Deterministic source bundler.

Zips your first-party package(s) into a byte-reproducible archive so that
identical code always yields an identical hash. That determinism is what makes
KFP caching honest downstream: the archive bytes ride inside each task's
container command, so same code -> same command -> cache hit; changed code ->
cache miss. Nothing here parses your code -- it only moves files.

stdlib only, runs on your laptop.
"""
from __future__ import annotations

import base64
import hashlib
import io
import zipfile
from pathlib import Path
from typing import Iterable

# A fixed epoch for every entry. zipfile embeds mtimes by default, which would
# make the archive bytes change on every run and defeat caching. DOS epoch.
_FIXED_DATE = (1980, 1, 1, 0, 0, 0)
# Fixed permission bits so file mode on disk can't leak into the hash either.
_FIXED_MODE = 0o644 << 16

_DEFAULT_IGNORE = ("__pycache__", ".pyc", ".pyo", ".ipynb_checkpoints")


def _iter_files(pkg_dir: Path, patterns: Iterable[str], ignore: Iterable[str]) -> list[Path]:
    out: list[Path] = []
    for pat in patterns:
        for p in pkg_dir.rglob(pat):
            if not p.is_file():
                continue
            if any(tok in p.as_posix() for tok in ignore):
                continue
            out.append(p)
    # Sort for stable archive ordering across machines/filesystems.
    return sorted(set(out), key=lambda p: p.as_posix())


def bundle_package(
    src_root: str | Path = "src",
    include: Iterable[str] = ("mypkg",),
    patterns: Iterable[str] = ("*.py",),
    ignore: Iterable[str] = _DEFAULT_IGNORE,
) -> dict:
    """Bundle one or more packages under ``src_root`` into a deterministic zip.

    Returns a dict with:
      - ``b64``    : base64 of the archive (no newlines) for in-spec transport
      - ``raw``    : the raw archive bytes (e.g. to write to disk for Spark addPyFile)
      - ``sha256`` : hex digest of the archive
      - ``bytes``  : archive size
      - ``files``  : sorted list of arcnames included (for sanity/debug)
    """
    src = Path(src_root)
    if not src.is_dir():
        raise FileNotFoundError(f"src_root not found: {src.resolve()}")

    arcnames: list[str] = []
    buf = io.BytesIO()
    # forceZip64=False keeps small archives byte-stable; compresslevel pinned so
    # the deflate stream is reproducible across zlib builds.
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for pkg in include:
            pkg_dir = src / pkg
            if not pkg_dir.is_dir():
                raise FileNotFoundError(f"package not found: {pkg_dir.resolve()}")
            for f in _iter_files(pkg_dir, patterns, ignore):
                arcname = f.relative_to(src).as_posix()  # e.g. "mypkg/transforms.py"
                zi = zipfile.ZipInfo(arcname, date_time=_FIXED_DATE)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = _FIXED_MODE
                zi.create_system = 3  # unix, fixed (default varies by OS)
                z.writestr(zi, f.read_bytes())
                arcnames.append(arcname)

    raw = buf.getvalue()
    return {
        "b64": base64.b64encode(raw).decode("ascii"),
        "raw": raw,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "files": arcnames,
    }


if __name__ == "__main__":
    import sys

    info = bundle_package(
        src_root=sys.argv[1] if len(sys.argv) > 1 else "src",
        include=sys.argv[2].split(",") if len(sys.argv) > 2 else ("mypkg",),
    )
    print(f"{info['bytes']} bytes  sha256={info['sha256'][:16]}  files={len(info['files'])}")
    for name in info["files"]:
        print("  ", name)
