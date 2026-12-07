PYTHON ?= python

.PHONY: test reproduce-tables

test:
	$(PYTHON) -m pytest -q

reproduce-tables:
	$(PYTHON) -m procmon_bench.demo --format markdown
