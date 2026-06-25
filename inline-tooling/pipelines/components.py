"""Pipeline components -- BYTE-IDENTICAL between dev and prod.

There is nothing dev-specific here: no archive parameter, no bootstrap import.
Each component just imports your real package. In prod the package is installed
in DEV_IMAGE's deps layer (or a prod image); in dev it's materialized to
/tmp/inline by the inline pass. The component can't tell the difference.
"""
from kfp import dsl

# Deps-only image: third-party deps + kfp runtime, but NOT mypkg. Rebuilt rarely
# (only when dependencies change), never when your library code changes.
DEV_IMAGE = "registry.internal/mlbase:deps-2026-06"


@dsl.component(base_image=DEV_IMAGE)
def load_step(n: int, out_data: dsl.Output[dsl.Dataset]):
    import json
    rows = [{"account": f"a{i % 3}", "amount": (i + 1) * 100} for i in range(n)]
    with open(out_data.path, "w") as f:
        json.dump(rows, f)


@dsl.component(base_image=DEV_IMAGE)
def normalize_step(in_data: dsl.Input[dsl.Dataset], out_data: dsl.Output[dsl.Dataset]):
    import json
    from mypkg.transforms import normalize          # resolves from /tmp/inline in dev
    with open(in_data.path) as f:
        rows = json.load(f)
    with open(out_data.path, "w") as f:
        json.dump(normalize(rows), f)


@dsl.component(base_image=DEV_IMAGE)
def report_step(in_data: dsl.Input[dsl.Dataset]) -> int:
    import json
    with open(in_data.path) as f:
        rows = json.load(f)
    print(f"rows={len(rows)} sample={rows[:2]}")
    return len(rows)


@dsl.component(base_image=DEV_IMAGE)
def spark_normalize_step(in_data: dsl.Input[dsl.Dataset], out_data: dsl.Output[dsl.Dataset]):
    """Distributed-Spark variant. The inline pass reaches the DRIVER (this
    container) but not executors -- they're separate processes. One guarded line
    ships the already-materialized inlined archive to executors via Spark's own
    mechanism. dev/prod-symmetric: in prod the file is absent and executors use
    the mypkg wheel baked into their Spark image, so it no-ops.
    """
    import os
    from pyspark.sql import SparkSession

    spark = SparkSession.builder.getOrCreate()

    _zip = "/tmp/inline/code.zip"          # persisted by the inline preamble (dev only)
    if os.path.exists(_zip):
        spark.sparkContext.addPyFile(_zip)  # -> mypkg importable on executors

    from mypkg.transforms import normalize  # driver-side import (from /tmp/inline in dev)

    def _featurize(part):
        return iter(normalize(list(part)))  # runs on EXECUTORS; needs the addPyFile above

    rdd = spark.sparkContext.textFile(in_data.path).map(__import__("json").loads)
    out = rdd.mapPartitions(_featurize).collect()
    with open(out_data.path, "w") as f:
        __import__("json").dump(out, f)
