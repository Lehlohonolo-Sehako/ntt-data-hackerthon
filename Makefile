PY ?= .venv/bin/python

.PHONY: setup test live mcp inspect synth lint deploy

setup:
	uv venv --python 3.12 .venv && uv pip install --python $(PY) -r requirements-dev.txt

test:
	$(PY) -m pytest -q

live:
	INVESTEC_LIVE=1 $(PY) -m pytest -q -m live

mcp:
	$(PY) gateway/local_mcp.py

inspect:
	npx @modelcontextprotocol/inspector --server-url http://127.0.0.1:8000/mcp --transport http

synth:
	$(PY) gateway.py synth

lint: synth
	.venv/bin/cfn-lint build/template.json

deploy:
	$(PY) gateway.py deploy --artifact-bucket $(BUCKET) --connect-instance-url $(CONNECT_URL) --connect-integration-id $(INTEGRATION_ID)
