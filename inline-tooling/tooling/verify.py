"""Offline verification of the inline-compile design. No cluster required.

Run:  PYTHONPATH=src:. python -m tooling.verify

Each check asserts ONE property and prints PASS/FAIL. Exit code is non-zero if
any check fails, so this drops straight into CI.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

import yaml
from kfp import compiler

from tooling.bundle import bundle_package
from tooling.inline_pass import compile_dev, _compile_raw, _preamble_b64, _is_python_component
from pipelines.pipeline import fraud_pipeline

SRC = "src"
PKG = ("mypkg",)
results: list[tuple[str, bool, str]] = []


def check(name: str):
    def deco(fn):
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"raised {type(e).__name__}: {e}"
        results.append((name, ok, detail))
        return fn
    return deco


def _python_execs(spec: dict) -> dict:
    return {
        k: v for k, v in spec["deploymentSpec"]["executors"].items()
        if _is_python_component(v.get("container", {}))
    }


def _cmd(spec: dict, exec_name: str) -> list:
    return spec["deploymentSpec"]["executors"][exec_name]["container"]["command"]


@check("1. bundle is byte-deterministic (same code -> same hash)")
def _():
    a = bundle_package(SRC, PKG)
    b = bundle_package(SRC, PKG)
    return a["sha256"] == b["sha256"], f"sha={a['sha256'][:12]} bytes={a['bytes']}"


@check("2. prod compile is clean (no blob, no preamble, no _inline key)")
def _():
    compiler.Compiler().compile(fraud_pipeline, "/tmp/_prod.yaml")
    text = pathlib.Path("/tmp/_prod.yaml").read_text()
    blob = bundle_package(SRC, PKG)["b64"]
    spec = yaml.safe_load(text)
    clean = (blob[:24] not in text) and ('exec "$@"' not in text) and ("_inline" not in spec)
    return clean, "prod spec carries no trace of the inline machinery"


@check("3. dev wraps exactly the python executors, nothing else changed")
def _():
    raw = _compile_raw(fraud_pipeline)
    n_py = len(_python_execs(raw))
    n = compile_dev(fraud_pipeline, "/tmp/_dev.yaml", bundle_package(SRC, PKG)["b64"])
    dev = yaml.safe_load(open("/tmp/_dev.yaml"))
    prod = yaml.safe_load(open("/tmp/_prod.yaml"))
    # For each python exec, dev command == ["sh","-c",PREAMBLE,"kfp-inline", *prod_command]
    tails_match = all(
        _cmd(dev, e)[4:] == _cmd(prod, e) and _cmd(dev, e)[3] == "kfp-inline"
        for e in _python_execs(prod)
    )
    return (n == n_py and tails_match), f"wrapped {n}/{n_py} python execs; inner command preserved verbatim"


@check("4. inline mechanism runs: code materializes + intra-pkg import resolves + args preserved")
def _():
    pkg = bundle_package(SRC, PKG)
    preamble = _preamble_b64(pkg["b64"])
    # Stand in for KFP's executor with a program that exercises the intra-package import
    # (transforms.py imports features.py) and echoes the trailing args KFP would append.
    prog = (
        "import sys;"
        "from mypkg.transforms import normalize;"
        "r=normalize([{'account':'a','amount':500},{'account':'a','amount':250}]);"
        "print('IMPORT_OK', r[1]['velocity'], 'ARGS', sys.argv[1:])"
    )
    original_command = ["python3", "-c", prog]
    original_args = ["--executor_input", "{{$}}"]   # KFP appends these; preamble must not eat them
    argv = ["sh", "-c", preamble, "kfp-inline", *original_command] + original_args

    shutil.rmtree("/tmp/inline", ignore_errors=True)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}  # mypkg ONLY reachable via /tmp/inline
    with tempfile.TemporaryDirectory() as d:
        p = subprocess.run(argv, cwd=d, env=env, capture_output=True, text=True)
    ok = (
        p.returncode == 0
        and "IMPORT_OK 2" in p.stdout                       # velocity computed -> features.py imported
        and "ARGS ['--executor_input', '{{$}}']" in p.stdout  # trailing args survived exec "$@"
    )
    return ok, p.stdout.strip() or p.stderr.strip()[:200]


@check("5. caching key tracks code: same code -> hit, touched file -> miss")
def _():
    def h(path):
        spec = yaml.safe_load(open(path))
        e = next(iter(_python_execs(spec)))
        return hashlib.sha256(repr(_cmd(spec, e)).encode()).hexdigest()[:12]

    compile_dev(fraud_pipeline, "/tmp/_d1.yaml", bundle_package(SRC, PKG)["b64"])
    compile_dev(fraud_pipeline, "/tmp/_d2.yaml", bundle_package(SRC, PKG)["b64"])
    same = h("/tmp/_d1.yaml") == h("/tmp/_d2.yaml")

    f = pathlib.Path(SRC) / "mypkg" / "features.py"
    orig = f.read_text()
    try:
        f.write_text(orig + "\n# touched\n")
        compile_dev(fraud_pipeline, "/tmp/_d3.yaml", bundle_package(SRC, PKG)["b64"])
        moved = h("/tmp/_d1.yaml") != h("/tmp/_d3.yaml")
    finally:
        f.write_text(orig)
    return (same and moved), f"unchanged->same={same}  changed->different={moved}"


@check("6. real KFP execution with code sourced ONLY from the inlined archive")
def _():
    # Materialize the archive exactly as the cluster would, then run the actual
    # component via kfp.local with src/ removed from the path -- so the only place
    # mypkg can come from is /tmp/inline. Proves the component contract works under
    # genuine KFP execution against inlined code. (kfp.local used as a TEST here,
    # not as the dev workflow.)
    shutil.rmtree("/tmp/inline", ignore_errors=True)
    import io, zipfile
    zipfile.ZipFile(io.BytesIO(bundle_package(SRC, PKG)["raw"])).extractall("/tmp/inline")

    # Run the real pipeline locally (artifact edges only resolve inside a
    # @dsl.pipeline, so we run fraud_pipeline, not hand-chained components).
    script = (
        "from kfp import local\n"
        "local.init(runner=local.SubprocessRunner(use_venv=False))\n"
        "from pipelines.pipeline import fraud_pipeline\n"
        "fraud_pipeline(n=6)\n"
        "print('LOCAL_OK')\n"
    )
    env = dict(os.environ)
    # path WITHOUT src -> mypkg resolvable only from /tmp/inline; keep pipelines/ importable
    env["PYTHONPATH"] = "/tmp/inline:" + os.getcwd()
    # kfp.local's subprocess re-runs the component's pip-install preamble; on an
    # externally-managed (PEP 668) python this is blocked. Harmless elsewhere.
    env["PIP_BREAK_SYSTEM_PACKAGES"] = "1"
    p = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env)
    # 'rows=6' from report_step + 'velocity' proves the intra-package import ran,
    # all from inlined code under genuine KFP execution.
    ok = ("LOCAL_OK" in p.stdout and "rows=6" in p.stdout and "velocity" in p.stdout)
    detail = next((l.strip() for l in p.stdout.splitlines() if "rows=" in l),
                  p.stderr.strip()[-200:])
    return ok, detail


def main() -> int:
    print("=" * 78)
    for name, ok, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
        print(f"        {detail}")
    print("=" * 78)
    n_pass = sum(1 for _, ok, _ in results if ok)
    print(f"{n_pass}/{len(results)} checks passed")
    return 0 if n_pass == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
