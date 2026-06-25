"""Run a REAL Spark job to test whether inlined code reaches EXECUTORS.

The inline pass delivers mypkg to the driver (the KFP component) via /tmp/inline.
Executors are separate processes. This proves: (1) without help, executor-side
imports of mypkg FAIL, and (2) shipping the *same inlined zip* via Spark's own
addPyFile makes the full transitive chain resolve on executors.

Run from /tmp with no mypkg on the path, so the ONLY way an executor can get
mypkg is through the shipped pyFile.
"""
import os
from pyspark.sql import SparkSession

ZIP = "/tmp/inline/code.zip"   # exactly what the inline preamble persists on the driver

spark = (
    SparkSession.builder
    .master("local[2]")
    .config("spark.driver.bindAddress", "127.0.0.1")
    .config("spark.driver.host", "127.0.0.1")
    .appName("inline-executor-test")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")
sc = spark.sparkContext

rows = [{"account": "a", "amount": 500}, {"account": "a", "amount": 250}]


def featurize_on_executor(_):
    # This body runs on an EXECUTOR (separate python worker process).
    # Exercises the full chain: transforms -> features + utils.setup -> utils.config
    from mypkg.transforms import normalize
    return normalize(rows)


# PHASE 1: no pyFiles. Driver has the code path delivered? No -- and neither do executors.
print("PHASE 1 (no addPyFile): executor import of mypkg should FAIL")
try:
    out = sc.parallelize([1]).map(featurize_on_executor).collect()
    print("  UNEXPECTED success:", out)
except Exception as e:
    msg = str(e).splitlines()
    hit = next((l for l in msg if "ModuleNotFoundError" in l or "No module named" in l), msg[0])
    print("  expected failure on executor:", hit.strip()[:90])

# PHASE 2: ship the SAME inlined zip via Spark's own mechanism.
print(f"PHASE 2 (sc.addPyFile({ZIP})): executor import should SUCCEED")
sc.addPyFile(ZIP)
out = sc.parallelize([1]).map(featurize_on_executor).collect()
result = out[0]
ok = (
    result[0]["amount"] == 5.0          # utils.config divisor applied (utils chain ran)
    and result[1]["velocity"] == 2      # features.add_velocity ran
)
print("  executor result:", result)
print("  full transitive chain ran on executor:", ok)

spark.stop()
print("SPARK_TEST_RESULT", "PASS" if ok else "FAIL")
