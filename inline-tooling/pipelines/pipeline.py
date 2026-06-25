"""Pipeline assembly -- also prod-identical. No knowledge of inlining."""
from kfp import dsl

from pipelines.components import load_step, normalize_step, report_step


@dsl.pipeline(name="fraud-dev")
def fraud_pipeline(n: int = 6):
    load = load_step(n=n)
    norm = normalize_step(in_data=load.outputs["out_data"])
    report_step(in_data=norm.outputs["out_data"])
