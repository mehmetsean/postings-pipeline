# ADR 15: One script rebuilds and checks the numbers in the README

Status: accepted.

Context: a number in the README that nobody recomputes drifts from the code. Some numbers come from a run (accuracy, dedup rates) and some come from a file or a constant (the seed, the coverage floor, the screenshot widths).

Options:

- Check only the numbers block that holds the run results.
- Also derive each other number from its source and check that the README sentence still holds it.
- Keep a hand-kept list of numbers in a test.

Decision: the second option. `scripts/reproduce_readme.py --check` rebuilds the numbers block from the seed 1 data and the saved replies in a temp folder with a fresh cache and compares it with the README line by line. It checks the format of `docs/benchmark.md` (every row, the machine row and the machine line), but not the seconds. It then derives the other numbers from `generate.EVAL_SEED`, `generate.EVAL_SIZE`, the coverage floor and `requires-python` in `pyproject.toml`, the request gap and paging constants in `config.py`, the PNG header widths and the largest row size in `docs/benchmark.md`, and requires one README phrase for each. A number that has no source is not written in the README. Last, it changes one digit in a copy and expects the check to fail.

Consequence: tests change each derived number in a README copy and expect failure, and change the saved replies and expect a numbers block difference. The check shows that the README matches the files and constants; it does not re-measure the benchmark seconds.
