.PHONY: bench gate-selftest clean

PYTHON_VERSION := 3.13

bench:
	@command -v python3 >/dev/null || (echo "python3 required (pinned $(PYTHON_VERSION))" && exit 1)
	@python3 --version
	@bash scripts/run.sh
	@python3 scripts/analyze.py

gate-selftest:
	@cd scripts && python3 gate.py selftest

clean:
	rm -rf results/raw results/summary.md results/.progress
