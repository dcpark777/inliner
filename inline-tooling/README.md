# KFP local inline-compile

Run KFP components and pipelines on your cluster from your laptop, picking up
live edits to your library **without rebuilding a Docker image** — while keeping
production code byte-identical and caching honest.

The whole thing is a single **local post-compile pass** over the compiled KFP
IR. No Docker changes. No bootstrap package in the image. No new runtime
services. Production CI compiles the same pipelines with stock
`Compiler().compile()` and never touches any of this.

---

## The problem

With KFP v2 lightweight components, `@dsl.component` ships only the *source text
of the function body* into the container. The moment a component needs to
`import mypkg...`, that code has to exist in the container some other way —
normally by baking your library into the image. So every library edit means a
rebuild, which kills the dev loop.

Options that don't fit a sandboxed enterprise setup:

- **Rebuild per edit** — slow, and needs registry push access on every change.
- **`kfp.local`** — fast, but runs off-cluster; can't exercise PVCs, real
  resources, or distributed Spork.
- **PVC-mounted source** — works on-cluster, but the cache key can't see code
  changes, so caching silently lies, and it needs RWX volumes + a sync step.

## The approach

Split the image into a **slow-changing deps layer** (third-party deps + the KFP
runtime, baked once, rebuilt rarely) and **fast-changing first-party code**
(your package). Don't bake the code in — deliver it at submit time:

1. **Bundle** `mypkg` into a deterministic zip on your laptop (zeroed
   timestamps → identical code yields identical bytes → a stable hash).
2. **Compile** the pipeline normally, then run a **local IR pass** that wraps
   each Python component's container `command` so it extracts that archive to
   `/tmp/inline` and puts it on `PYTHONPATH` *before* KFP's executor runs.
3. **Submit** from your laptop. The cluster does the work; the image never moves.

The archive bytes ride inside the container command, so the **cache key reflects
exactly what code ran**: unchanged code → cache hit, edited code → cache miss.

### Why not AST inlining?

"Flatten the call graph into one function" is undecidable in Python (dynamic
dispatch, registries, `getattr`, decorators, import side effects) and buys
nothing the archive doesn't already give you. Shipping the whole importable
package is robust *because it refuses to understand the code* — it just moves
files. Intra-package and transitive imports work at any depth as a result.

---

## Project structure

```
repo/
  pyproject.toml          # declares mypkg
  src/mypkg/              # THE ONLY thing bundled + installed in the image
    __init__.py
    transforms.py         #   imports features (sibling) + utils.setup (subpkg)
    features.py
    utils/
      __init__.py
      setup.py            #   imports utils.config (transitive)
      config.py
  pipelines/              # KFP DAG — compile-time only, NOT shipped inside mypkg
    components.py
    pipeline.py
  tooling/                # laptop-only; prod never imports this
    bundle.py             #   deterministic zip + hash
    inline_pass.py        #   the local IR post-compile pass
    submit.py             #   bundle -> compile-with-inline -> submit
    verify.py             #   offline verification harness (no cluster needed)
    spark_executor_test.py#   real Spark before/after addPyFile proof
  Makefile
```

A flat layout (`mypkg/` at the repo root, no `src/`) also works — pass
`bundle_package(src_root=".")`. The `src/` layout only adds import-honesty,
which `verify.py` already enforces.

**The boundaries that make it work**

- `src/mypkg` is self-contained: it may import third-party deps (in the image)
  and anything under `mypkg`, but never `pipelines/` or `tooling/`. That
  closure is what makes transitive imports ship completely.
- `pipelines/` references `mypkg` only **inside component bodies**, so the
  compile environment needs `kfp` + `tooling`, not your library's deps.
- `tooling/` is dev-only and never on the prod code path.

---

## Usage

```bash
# one-time: deps-only image built in CI with your third-party deps + kfp,
# but NOT mypkg. Point DEV_IMAGE in pipelines/components.py at it.

make dev            # bundle -> compile WITH inline pass -> submit from laptop
make compile-prod   # what CI runs: plain compile, tooling/ never imported
make verify         # offline verification, no cluster
```

The inner loop:

```bash
vim src/mypkg/transforms.py
make dev            # new run on the cluster with the new code, no rebuild
```

The run is named after the code hash (`dev-<sha8>`), so your KFP run list reads
like a code-version changelog.

### Components are prod-identical

```python
@dsl.component(base_image=DEV_IMAGE)
def normalize_step(in_data: dsl.Input[dsl.Dataset], out_data: dsl.Output[dsl.Dataset]):
    import json
    from mypkg.transforms import normalize   # resolves from /tmp/inline in dev,
                                              # from the wheel in prod — identically
    rows = json.load(open(in_data.path))
    json.dump(normalize(rows), open(out_data.path, "w"))
```

The only discipline: **all imports go in the function body** (lightweight
components ship only the body's source). Nothing in the component is
dev-specific — no archive parameter, no bootstrap import.

---

## How the wrap works

A container runs `command + args` as argv. The pass rewrites each Python
component's command to:

```
["sh", "-c", PREAMBLE, "kfp-inline", *original_command]
```

Inside that shell `$0` = `"kfp-inline"` and `$@` = the original command followed
by the untouched original args. `PREAMBLE` extracts the archive and exports
`PYTHONPATH`, then `exec "$@"` re-runs KFP's **exact original invocation**, now
with the code in place. KFP's executor is never modified; the pass never parses
your Python — it only manipulates one stable IR location,
`deploymentSpec.executors[*].container.command`.

Transport is **in-spec base64**: the zipped code rides inside the pipeline spec
you already submit — no bucket, no creds, no egress. It's bounded by the
Argo/etcd spec object-size ceiling (base64 inflates the zip ~1.33×), so
`submit.py` guards against oversized packages. If you ever trip it, trim what's
bundled or stage the zip on a PVC and point the preamble at the file — there's
no object store in this design. The preamble persists `/tmp/inline/code.zip`,
which Spark's `addPyFile` reuses (see below).

---

## No Docker changes

The preamble needs only `sh`, `printf`, `base64`, `python3`, and stdlib
`zipfile` — all stock in any Python image. It adds **no** bootstrap package,
bakes in **no** `mypkg`, and does **not** change the entrypoint. The only
standing requirement is the existing premise: your third-party **deps** live in
the image (runtime install is off in the sandbox). The tooling ships your code,
never your deps.

---

## Spark

Two cases, and the distinction matters:

- **Local mode** (`local[*]`) inside a component: the driver *is* the component
  process, so `/tmp/inline` on `PYTHONPATH` covers everything. No extra steps.

- **Distributed** (separate executors): the inline pass reaches the **driver**
  (the component container) but **not executors** — they're separate processes.
  Bridge it with one guarded line that ships the same already-materialized
  archive through Spark's own mechanism:

  ```python
  _zip = "/tmp/inline/code.zip"
  if os.path.exists(_zip):
      spark.sparkContext.addPyFile(_zip)   # mypkg now importable on executors
  ```

  dev/prod-symmetric: in prod the file is absent and executors use the `mypkg`
  wheel in their Spark image, so it no-ops. Still no Docker change, no compile
  change. See `spark_normalize_step` in `pipelines/components.py` and the
  before/after proof in `tooling/spark_executor_test.py`.

  Caveats: the executor image must already carry your code's **deps**
  (`addPyFile` ships pure-Python code, not C-extensions). And if you submit via
  the spark-on-k8s **operator** (a `SparkApplication` CR with its own pods)
  rather than client-mode-in-the-component, the inline pass governs only the
  submitting component, not those pods — there you'd point `spark.submit.pyFiles`
  at a PVC-staged copy of the zip.

---

## Verification

`make verify` runs six offline checks (no cluster), each asserting one property:

1. bundle is byte-deterministic (same code → same hash)
2. prod compile is clean (no blob, no preamble, no `_inline` key)
3. dev wraps exactly the Python executors; inner command preserved verbatim
4. inline mechanism runs: code materializes, intra-pkg import resolves, args preserved
5. caching key tracks code: unchanged → hit, touched file → miss
6. real KFP execution with code sourced ONLY from the inlined archive

`tooling/spark_executor_test.py` additionally runs a real Spark job proving the
executor `ModuleNotFoundError` before `addPyFile` and success after.

The one thing `verify` can't cover offline is the live `create_run` — smoke-test
that once against your cluster; everything upstream of it is proven.

---

## Gotchas

- **Non-Python package data** (a `config.yaml` inside the package) isn't shipped
  by default — the bundler globs `*.py`. Add patterns:
  `bundle_package(patterns=("*.py", "*.yaml", "*.json"))`.
- **Sibling top-level packages**: if `utils/` is `src/utils/` rather than
  `src/mypkg/utils/`, add it: `include=("mypkg", "utils")`. Keeping it under
  `mypkg` is covered automatically.
- **Subpackages need `__init__.py`** (explicit > namespace packages, for a
  deterministic hash).
- **Version coupling**: pin `kfp`. The pass asserts the IR schema and bails if it
  wrapped zero executors, so an upgrade that changes the shape fails on your
  laptop, not the cluster. The coupling constants live in `inline_pass.py`
  (`_SUPPORTED_SCHEMA_PREFIX`, `_PYTHON_EXECUTOR_MARKER`).
