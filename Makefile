PY ?= .venv/bin/python
export PYTHONPATH := src

.PHONY: setup seed test eval demo serve inspect gate static-demo mcp check-example heal verify-wasm proofs impact
setup:
	python3 -m venv .venv
	.venv/bin/pip install -r requirements.lock
	.venv/bin/pip install -e . --no-deps
seed:
	$(PY) -m lipigate.cli seed
test:
	$(PY) -m pytest -q
eval:
	$(PY) -m eval.run_eval
demo:
	$(PY) -m lipigate.cli demo
gate:
	$(PY) -m lipigate.cli gate
serve:
	$(PY) -m lipigate.cli serve --port 8765
inspect:
	$(PY) -m lipigate.cli inspect
static-demo:
	$(PY) scripts/build_static_demo.py
mcp:
	$(PY) -m lipigate.cli mcp
check-example:
	$(PY) -m lipigate.cli check examples/real-catalog || test $$? -eq 1
heal:
	$(PY) -m lipigate.cli heal
verify-wasm:
	node scripts/verify_wasm.mjs
proofs:
	$(PY) scripts/make_proofs.py
impact:
	$(PY) -m lipigate.cli impact
