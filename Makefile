VENV ?= $(if $(TZ_SCRATCH),$(TZ_SCRATCH)/venv-postings-pipeline,.venv)
BIN = $(VENV)/bin
BENCH ?= $(if $(filter /%,$(VENV)),$(VENV)-bench,$(HOME)/.cache/postings-pipeline-bench)

.PHONY: setup lint types text test data eval-dedup demo reproduce all

setup:
	uv venv --clear --python 3.12 $(VENV)
	uv pip install --python $(BIN)/python -e ".[dev]"

lint:
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .

types:
	$(BIN)/mypy --strict src

text:
	$(BIN)/python -m postings_pipeline.textcheck

test:
	BENCH_SCRATCH=$(BENCH) $(BIN)/pytest

data:
	@test -n "$(OUT)" || { echo "error: set OUT, for example make data OUT=/path/to/folder"; exit 1; }
	$(BIN)/python -m postings_pipeline.generate --seed 1 --n 500 --out $(OUT)

eval-dedup:
	$(BIN)/python scripts/eval_dedup.py

demo:
	$(BIN)/python -m postings_pipeline.demo

reproduce:
	$(BIN)/python scripts/reproduce_readme.py --check

all: lint types text test reproduce
