"""Dev entry point: bundle -> compile-with-inline -> submit, all from your laptop.

    python -m tooling.submit

Edit anything under src/mypkg, rerun this, and a new run lands on the cluster
with the new code. The image never moves.

Transport is in-spec base64: the zipped code rides inside the pipeline spec you
already submit -- no bucket, no creds, no egress.
"""
from __future__ import annotations

from tooling.bundle import bundle_package
from tooling.inline_pass import compile_dev
from pipelines.pipeline import fraud_pipeline

_OUT = "/tmp/dev_pipeline.yaml"

# Zipped source rides inside the pipeline spec; base64 inflates it ~1.33x, and
# Argo/etcd cap spec object size. This is a generous guard, not a hard limit --
# if you ever trip it, stage the zip on a PVC and point the preamble at the file
# rather than reaching for object storage.
_SPEC_CEILING = 750_000  # bytes of raw zip


def main() -> None:
    pkg = bundle_package(src_root="src", include=("mypkg",))
    print(f"bundled {pkg['bytes']}B  sha={pkg['sha256'][:12]}  files={len(pkg['files'])}")

    if pkg["bytes"] > _SPEC_CEILING:
        raise SystemExit(
            f"package is {pkg['bytes']}B zipped, over the ~{_SPEC_CEILING}B spec guard. "
            f"Trim what's bundled (e.g. tighter `include`/`patterns`) or switch to a "
            f"PVC-staged zip."
        )

    n = compile_dev(fraud_pipeline, _OUT, pkg["b64"])
    print(f"compiled {_OUT}  wrapped={n} executors  transport=in-spec base64")

    # Submit to the cluster. Import-local so bundle/compile stay usable offline.
    from kfp import Client

    run = Client().create_run_from_pipeline_package(
        _OUT,
        arguments={"n": 6},
        run_name=f"dev-{pkg['sha256'][:8]}",   # run name == code version
    )
    print("submitted run:", getattr(run, "run_id", run))


if __name__ == "__main__":
    main()
