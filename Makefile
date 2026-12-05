IMAGE ?= yubi-bond

.PHONY: run test run-local bench ui ui-docker
# ONE COMMAND (container, reproducible):   make run
run:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE)

# Same thing without Docker (needs Python >= 3.10, nothing to install):
run-local:
	PYTHONPATH=src python3 -m yubi_bond

# Invariant / unit / edge-case suite (62 tests, about 2 s)
test:
	PYTHONPATH=src python3 -m unittest discover -s tests -v

test-docker:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE) python -m unittest discover -s tests

bench:
	PYTHONPATH=src python3 -c "from datetime import date; from yubi_bond import bench; import pprint; pprint.pprint(bench.run(date(2026,12,7)))"

# Web UI (standard library only) -> open http://localhost:8000
ui:
	PYTHONPATH=src python3 -m yubi_bond.web --port 8000

ui-docker:
	docker build -t $(IMAGE) .
	docker run --rm -p 8000:8000 $(IMAGE) python -m yubi_bond.web --host 0.0.0.0 --port 8000
