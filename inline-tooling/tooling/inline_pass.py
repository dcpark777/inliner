"""Local post-compile pass that injects code-materialization into the KFP IR.

This is the whole dev/prod split. Production calls plain
``Compiler().compile()`` and never imports this module. Dev compiles the same
pipeline, then runs ``inline_pass`` over the resulting ``PipelineSpec`` to wrap
each Python-component executor's container command so that, at runtime, your
bundled source is extracted and put on PYTHONPATH *before* KFP's executor runs.

Robustness comes from refusing to understand the payload: we never parse your
Python. We manipulate one structured, stable location in the compiled IR --
``deploymentSpec.executors[*].container.command`` -- and wrap it without caring
what's inside.

The wrap trick
--------------
A container runs ``command + args`` as argv. We rewrite command to::

    ["sh", "-c", PREAMBLE, "kfp-inline", *original_command]

Inside that shell, ``$0`` = "kfp-inline" and ``$@`` = original_command followed
by the (untouched) original args. PREAMBLE sets up the code, then ``exec "$@"``
re-runs the *exact* original invocation verbatim -- KFP's executor untouched --
but now with /tmp/inline already on PYTHONPATH. ``exec`` preserves the env, so
the path survives into KFP's inner python process.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import yaml
from kfp import compiler

# Pin the compiled-IR contract we depend on. The executor/container/command
# shape has been stable across kfp 2.x, but assert it so a surprising upgrade
# fails loudly on the laptop instead of mysteriously on the cluster.
_SUPPORTED_SCHEMA_PREFIX = "2."          # pipelineSpec schemaVersion
_EXEC_KEY = "deploymentSpec"
_PYTHON_EXECUTOR_MARKER = "kfp.dsl.executor_main"  # identifies lightweight py components

_EXTRACT_DIR = "/tmp/inline"


def _preamble_b64(archive_b64: str) -> str:
    # base64's alphabet (A-Za-z0-9+/=) contains no single quote, so single-quoting
    # the blob in shell is safe. b64encode emits no newlines.
    return (
        "set -e\n"
        f"mkdir -p {_EXTRACT_DIR}\n"
        f"printf '%s' '{archive_b64}' | base64 -d > {_EXTRACT_DIR}/code.zip\n"
        f"python3 -c \"import zipfile; zipfile.ZipFile('{_EXTRACT_DIR}/code.zip')"
        f".extractall('{_EXTRACT_DIR}')\"\n"
        f"export PYTHONPATH={_EXTRACT_DIR}:$PYTHONPATH\n"
        'exec "$@"\n'
    )


def _is_python_component(container: dict) -> bool:
    cmd = container.get("command")
    if not isinstance(cmd, list):
        return False
    return any(_PYTHON_EXECUTOR_MARKER in str(part) for part in cmd)


def _assert_shape(spec: dict) -> None:
    schema = str(spec.get("schemaVersion", ""))
    if not schema.startswith(_SUPPORTED_SCHEMA_PREFIX):
        raise RuntimeError(
            f"unexpected pipeline schemaVersion {schema!r}; this pass was written "
            f"for {_SUPPORTED_SCHEMA_PREFIX}x. Re-verify the IR shape before using."
        )
    if _EXEC_KEY not in spec or "executors" not in spec[_EXEC_KEY]:
        raise RuntimeError(
            f"compiled spec missing {_EXEC_KEY}.executors; IR shape changed."
        )


def inline_pass(spec: dict, preamble: str, *, only_python: bool = True) -> dict:
    """Return a new spec with code-materialization wrapped into executors.

    ``only_python=True`` (default) wraps only lightweight Python components --
    the ones that ``import mypkg``. Explicit container components are left alone
    (they may lack python3/base64 and don't need your source).
    """
    import copy

    spec = copy.deepcopy(spec)
    _assert_shape(spec)

    wrapped = 0
    for name, ex in spec[_EXEC_KEY]["executors"].items():
        container = ex.get("container")
        if not container or "command" not in container:
            continue  # dag / importer / commandless executor
        if only_python and not _is_python_component(container):
            continue
        original = list(container["command"])
        container["command"] = ["sh", "-c", preamble, "kfp-inline", *original]
        wrapped += 1

    if wrapped == 0:
        raise RuntimeError(
            "inline_pass wrapped 0 executors -- nothing matched. Check only_python "
            "or whether the pipeline has any lightweight Python components."
        )
    spec.setdefault("_inline", {})["wrapped_executors"] = wrapped
    return spec


# ---- compile entry points ---------------------------------------------------

def _compile_raw(pipeline_func) -> dict:
    with tempfile.TemporaryDirectory() as d:
        raw = Path(d) / "raw.yaml"
        compiler.Compiler().compile(pipeline_func, str(raw))
        return yaml.safe_load(raw.read_text())


def compile_dev(pipeline_func, out_path: str, archive_b64: str, *, only_python: bool = True) -> int:
    """Compile + inline (in-spec base64). Returns #executors wrapped."""
    spec = inline_pass(_compile_raw(pipeline_func), _preamble_b64(archive_b64),
                       only_python=only_python)
    Path(out_path).write_text(yaml.safe_dump(spec, sort_keys=False))
    return spec["_inline"]["wrapped_executors"]
