# Dev loop: bundle -> compile WITH inline pass -> submit. Runs from your laptop.
dev:
	PYTHONPATH=src:. python -m tooling.submit

# What CI runs for prod. Plain compile; tooling/ is never imported.
compile-prod:
	PYTHONPATH=src:. python -c "from kfp import compiler; \
	from pipelines.pipeline import fraud_pipeline; \
	compiler.Compiler().compile(fraud_pipeline, 'dist/pipeline.yaml')"

# Offline verification — no cluster needed.
verify:
	PYTHONPATH=src:. python -m tooling.verify
