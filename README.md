# postings-pipeline

Status: all 8 build steps are done: the posting schema, the validator with its two extra rules, the NOTICE.txt writer, the seeded synthetic generator (two template families, labels, answer key), the text check, the normalizer, dedup with repost and stale rules, the dedup scoring script, the loader, the export (bulk NDJSON and static JSON), `report.json` and the `postings-pipeline` command, then the extraction core: the provider interface with a fake provider, the prompt, the reply check, retries, a SQLite cache of final outcomes, a regex baseline and the scoring script, then the Ollama provider (loopback only), the replay provider, the recorder and a committed file of saved model replies that the scoring script can score with no Ollama. Then step 5: the run command can extract with the regex baseline or with replayed model replies, keeps a cache and a state file so a warm rerun makes no model call and writes the same bytes, and `benchmarks/run.py` has a measured table in [docs/benchmark.md](docs/benchmark.md). Then step 6: readers for Greenhouse, Lever and Ashby replies (`adapters.py`, tested on hand-written fixtures in `fixtures/`) and a `fetch` command that downloads postings by hand into a folder outside the repo (`fetch.py`). Then step 7: `make demo` writes a static demo page, [docs/demo/index.html](docs/demo/index.html). Then step 8: `scripts/reproduce_readme.py --check` rebuilds the numbers quoted below. Without `--extract` the export uses the generator labels in place of extraction. Step 8 is this README, `scripts/reproduce_readme.py` and the release notes. The design is in [docs/spec.md](docs/spec.md).

postings-pipeline turns raw job posting text into clean, deduplicated, structured records and measures how well a local language model and a plain regex baseline extract the fields. Why: extraction scores on a model alone say little, so every model number sits next to a regex baseline and a held-out template family. It writes a seeded set of synthetic postings with the true field values and an answer key, cleans and deduplicates them, flags stale postings and exports the kept postings. The run command extracts with the regex baseline or with saved replies of two local models when it is given `--extract`.

Demo: [docs/demo/index.html](docs/demo/index.html) (open it from the file system; two screenshots are in `docs/screenshots/`).

## Check it

1. Install: `make setup`
2. Run the checks: `make all`
3. Write a data set: `make data OUT=DIR`. This runs `python -m postings_pipeline.generate --seed 1 --n 500 --out DIR`.
4. Run the pipeline: `postings-pipeline run --in DIR --out OUT_DIR`. The as-of date comes from `DIR/plan.json`; `--as-of YYYY-MM-DD` overrides it.
5. Score extraction: `python scripts/eval.py DIR`. It prints precision and recall per field for the regex baseline, family A and family H apart. The metric definitions are at the top of the script.
6. Score saved model replies: `python scripts/eval.py DIR --replies data/replies.jsonl`. It needs no Ollama. The file holds the replies of two local models for the seed 1 run of 500 postings (make it with `make data OUT=DIR`). Add `--model NAME` to score one model.
7. Record replies again (needs Ollama on localhost and both models pulled; tests and CI never do this): `python scripts/record_replies.py DIR --model qwen3:8b --model llama3.2:3b`. It rewrites `data/replies.jsonl`.
8. Extract in the run command: `postings-pipeline run --in DIR --out OUT_DIR --extract regex`, or `--extract llama3.2:3b --replies data/replies.jsonl` for saved model replies (the replies fit the seed 1 run of 500 postings). The command prints the model calls, the cache hits and how many postings are new, changed, unchanged and removed since the last run. Every model call counts, so a retry after a bad reply is one more call. Changed means the clean description changed; title, company, location and the other fields are not compared. Removed means a posting that was exported last run and is no longer exported now, whether it left the input, became a duplicate or failed. The state file holds only exported postings, so a failed posting is in none of the four counters. Run it twice: the second run prints `model calls: 0` and writes the same files. The cache is `OUT_DIR/cache.sqlite` and the state is `OUT_DIR/state.json` unless `--cache` or `--state` say otherwise. The cache is created on the first stored answer. `--state` and `--cache` must be two different files, outside `--in`, and may not be named like an export or report file in `--out`. A posting whose extraction fails or whose record is invalid is left out and listed in `report.json` with its reason.
9. Run the benchmark (about 1.5 minutes): `python benchmarks/run.py --scratch DIR`, with DIR outside the repo and the temp folder. The table and the machine line are in [docs/benchmark.md](docs/benchmark.md).
10. Read the fixtures: `pytest tests/test_adapters.py --no-cov`. The three files in `fixtures/` are hand-written with synthetic text and example.com urls.
11. Fetch postings by hand (not run by tests or CI): `postings-pipeline fetch --source greenhouse --board example-board --company "COMPANY NAME" --out DIR`, with `--source` one of greenhouse, lever or ashby, `example-board` replaced by a real board token, and DIR outside the repo. It sends at most one request per second, refuses a blank company, refuses a DIR that resolves inside the repo and writes only `DIR/postings.jsonl`. The repo check uses two roots: the folder this package was installed from (right for an editable install) and the top folder of the git repo in the current directory, from `git rev-parse --show-toplevel`. A DIR inside either one is refused. The check compares real folders, so a different spelling of the path (upper or lower case on macOS) or a symlink is caught. It runs once before the fetch, so a link made while the fetch runs is not covered. Then run `postings-pipeline run --in DIR --out OUT_DIR --extract regex --as-of YYYY-MM-DD`. The terms notes for each API are in [DATA.md](DATA.md). Fetched text belongs to its owners and stays out of git.
12. Build the demo page: `make demo`. It makes the seed 1 run of 500 postings in a temp folder, runs the pipeline with the regex baseline and with the saved replies of both models, and writes `docs/demo/index.html` and `docs/demo/NOTICE.txt`. The page shows the run report, precision and recall per field for family A and family H, one near duplicate pair with its shared shingles, and the benchmark tables copied from `docs/benchmark.md`. It is one file with inline CSS and an inline SVG diagram and makes no external call. Open it in a browser from the file system. `tests/test_demo.py` checks escaping, byte equal output, no external links and that the committed page is current. The two screenshots in `docs/screenshots/` show the page at 1366 and 390 pixel widths.
13. Score dedup: `make eval-dedup`. It tunes the threshold on seed 2, checks it against `DEDUP_THRESHOLD` in `src/postings_pipeline/config.py`, and prints precision and recall on the seed 1 run, with and without the expected misses.
14. Check the numbers quoted in this README: `make reproduce`. It runs `python scripts/reproduce_readme.py --check`. It needs no Ollama and no 100,000 posting run. It rebuilds the seed 1 data in a fresh temp folder with a fresh cache, scores the saved replies, compares the block under "Numbers" with the result, and checks that `docs/benchmark.md` has every timing and memory row in the right format (presence and format only, the seconds are not re-measured). It then changes one number in a copy of the block and expects the check to fail.

`make all` runs ruff, ruff format, mypy in strict mode, the text check (no em dash, no en dash, no hidden characters, no banned words in docs, and PNG files parsed chunk by chunk: valid header, chunk order, CRC, exact pixel data size and nothing after IEND) pytest with a coverage floor of 90 percent and the reproduce check. The benchmark test needs a folder outside the temp folder: `make test` sets `BENCH_SCRATCH`, and plain `pytest` uses `TZ_SCRATCH` or `BENCH_SCRATCH`, otherwise that test is skipped. The generator writes `postings.jsonl`, `labels.jsonl`, `plan.json` and `NOTICE.txt` into DIR. Same seed, same bytes. The pipeline writes `bulk.ndjson`, `postings.json`, `report.json` and `NOTICE.txt` into OUT_DIR. The same input and as-of date give byte-equal files.

## Numbers

Synthetic data only. Accuracy is exact match, precision and recall as defined at the top of `scripts/eval.py`. Family A is the template family the baseline was written against; family H is held out. All fields are in [docs/benchmark.md](docs/benchmark.md).

<!-- numbers:start -->
Seed 1, 500 synthetic postings, rebuilt by `python scripts/reproduce_readme.py --check`.

| Extractor | Family | remote_policy exact | salary_min precision | salary_min recall |
| --- | --- | --- | --- | --- |
| regex | A | 1.000 | 1.000 | 1.000 |
| regex | H | 0.000 | n/a | 0.000 |
| llama3.2:3b | A | 1.000 | 0.988 | 0.988 |
| llama3.2:3b | H | 0.686 | 0.525 | 0.540 |
| qwen3:8b | A | 1.000 | 1.000 | 1.000 |
| qwen3:8b | H | 1.000 | 1.000 | 1.000 |

- dedup precision 1.0000
- dedup recall 0.9286
- dedup recall without expected misses 1.0000
- predicted links 65, planted links 70
<!-- numbers:end -->

## Limits

- The records come from templates and word lists written by hand. They say nothing about real postings.
- The validator checks the schema in [schemas/posting.schema.json](schemas/posting.schema.json) and two salary rules. It does not check that a company or a place exists.
- With `--extract regex`, postings of family H fail the schema check (the baseline finds no work mode), so they are listed in `report.json` and not exported.
- The Lever reader takes the posted date from `createdAt`, which the Lever README field table does not list, so a live Lever run is not checked against the docs. Live replies are not covered by any test.
- The Greenhouse reader takes the posted date from `updated_at`, which moves on every edit, so on real data the stale and repost rules see edited postings as new.
- One bad posting rejects the whole batch. This is strict by design: nothing is written when any posting fails the reader.
- Lever paging is tested only with a fake fetcher. A Lever board with 5,000 postings or more fails with an error.
- The regex baseline matches family A phrasings, so on fetched postings it finds no work mode and the run command lists them in `report.json` as failed.
- Model rows of the benchmark replay saved replies. They do not time a live model.
- Dedup blocks on company and title, so a near duplicate with changed company or title text is missed. The generator plants such cases and the scoring script reports recall with and without them.
- The regex baseline matches family A phrasings only. On family H it finds no field by design, and its default currency `USD` is the only value it returns there. `python scripts/eval.py DIR` prints both tables.
- Stale uses the posted date only. It does not know whether a posting is still open.
- Generated names can match a real business by chance.
- Only Python 3.12 on one machine is tested.

All data in the repo is synthetic. Data from the `fetch` command is not, and stays outside the repo. See [DATA.md](DATA.md).

Learning and portfolio software, provided as is. It is not a hiring, legal or employment advice tool, and it gives no guarantee about the accuracy of any extracted field or duplicate decision.

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

Outside code contributions are not accepted. Bug reports by issue are fine. Third-party parts keep their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
