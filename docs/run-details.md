# Run details

Longer notes for the commands in the [README](../README.md). Each section keeps the text of one command. DIR is a folder made by `make data OUT=DIR`.

## Record replies again

Record replies again (needs Ollama on localhost and both models pulled; tests and CI never do this): `python scripts/record_replies.py DIR --model qwen3:8b --model llama3.2:3b`. It rewrites `data/replies.jsonl`.

## Extract in the run command: state and cache rules

Extract in the run command: `postings-pipeline run --in DIR --out OUT_DIR --extract regex`, or `--extract llama3.2:3b --replies data/replies.jsonl` for saved model replies (the replies fit the seed 1 run of 500 postings). The command prints the model calls, the cache hits and how many postings are new, changed, unchanged and removed since the last run. Every model call counts, so a retry after a bad reply is one more call. Changed means the clean description changed; title, company, location and the other fields are not compared. Removed means a posting that was exported last run and is no longer exported now, whether it left the input, became a duplicate or failed. The state file holds only exported postings, so a failed posting is in none of the four counters. Run it twice: the second run prints `model calls: 0` and writes the same files. The cache is `OUT_DIR/cache.sqlite` and the state is `OUT_DIR/state.json` unless `--cache` or `--state` say otherwise. The cache is created on the first stored answer. `--state` and `--cache` must be two different files, outside `--in`, and may not be named like an export or report file in `--out`. A posting whose extraction fails or whose record is invalid is left out and listed in `report.json` with its reason.

## Run the benchmark

Run the benchmark (slow, the all pairs row is the longest): `python benchmarks/run.py --scratch DIR`, with DIR outside the repo and the temp folder. The options are checked before any job starts: `--n` from 20 to 1,000,000, `--sample` from 20 to 50,000 and smaller than `--n`, `--model-sample` from 1 to 500. The table and the machine line are in [docs/benchmark.md](benchmark.md).

## Read the fixtures

Read the fixtures: `pytest tests/test_adapters.py --no-cov`. The three files in `fixtures/` are hand-written with synthetic text and example.com urls.

## Fetch postings by hand: fetch rules

Fetch postings by hand (not run by tests or CI): `postings-pipeline fetch --source greenhouse --board example-board --company "COMPANY NAME" --out DIR`, with `--source` one of greenhouse, lever or ashby, `example-board` replaced by a real board token, and DIR outside the repo. It sends at most one request per second, refuses a blank company, refuses a DIR that resolves inside the repo and writes only `DIR/postings.jsonl`. The repo check uses two roots: the folder this package was installed from (right for an editable install) and the top folder of the git repo in the current directory, from `git rev-parse --show-toplevel`. A DIR inside either one is refused. The check compares real folders, so a different spelling of the path (upper or lower case on macOS) or a symlink is caught. It runs once before the fetch, so a link made while the fetch runs is not covered. Then run `postings-pipeline run --in DIR --out OUT_DIR --extract regex --as-of YYYY-MM-DD`. The terms notes for each API are in [DATA.md](../DATA.md). Fetched text belongs to its owners and stays out of git.

## Build the demo page

Build the demo page: `make demo`. It makes the seed 1 run of 500 postings in a temp folder, runs the pipeline with the regex baseline and with the saved replies of both models, and writes `docs/demo/index.html` and `docs/demo/NOTICE.txt`. The page shows the run report, precision and recall per field for family A and family H, one near duplicate pair with its shared shingles, and the benchmark tables copied from `docs/benchmark.md`. It is one file with inline CSS and an inline SVG diagram and makes no external call. Open it in a browser from the file system. `tests/test_demo.py` checks escaping, byte equal output, no external links and that the committed page is current. The two screenshots in `docs/screenshots/` show the page at 1366 and 390 pixel widths.

## Score dedup

Score dedup: `make eval-dedup`. It tunes the threshold on seed 2, checks it against `DEDUP_THRESHOLD` in `src/postings_pipeline/config.py`, and prints precision and recall on the seed 1 run, with and without the expected misses.

## What make all runs and what the commands write

`make all` runs ruff, ruff format, mypy in strict mode, the text check (no em dash, no en dash, no hidden characters, no banned words in docs, and PNG files parsed chunk by chunk: valid header, chunk order, CRC, exact pixel data size and nothing after IEND) pytest with a coverage floor of 90 percent and the reproduce check. The benchmark test needs a folder outside the temp folder: `make test` sets `BENCH_SCRATCH` (next to the virtual environment when `VENV` is an absolute path, otherwise `~/.cache/postings-pipeline-bench`), and plain `pytest` uses `TZ_SCRATCH` or `BENCH_SCRATCH`, otherwise that test is skipped. The generator writes `postings.jsonl`, `labels.jsonl`, `plan.json` and `NOTICE.txt` into DIR. Same seed, same bytes. The pipeline writes `bulk.ndjson`, `postings.json`, `report.json` and `NOTICE.txt` into OUT_DIR. The same input and as-of date give byte-equal files.
