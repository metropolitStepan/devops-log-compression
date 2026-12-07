PYTHON ?= python3

.PHONY: study check

study:
	$(PYTHON) benchmark.py

check:
	$(PYTHON) -m unittest -v
