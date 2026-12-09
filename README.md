# postings-pipeline

**Problem.** Raw job postings are messy: HTML, repeated text, reposts and old postings. A language model can pull out fields such as work mode (remote_policy) and salary, but a model score on its own says little about how it fails on new wording.

**What was measured.** Exact match, precision and recall per field for a regex baseline and for saved replies of two local models, on the template family the baseline was written against (A) and on a held-out family (H). Also dedup precision and recall against planted duplicates. Seed 1, 500 synthetic postings, rebuilt by `make reproduce`.

**Result.** On synthetic data, the regex baseline gets 1.000 exact match on remote_policy for family A and 0.000 on family H, so it only reads the phrasings it was written for. On family H, llama3.2:3b gets 0.686 on remote_policy and 0.525 salary_min precision; qwen3:8b gets 1.000 on both. Dedup precision is 1.0000 and recall 0.9286; the misses are planted near duplicates whose company or title text changed (see Limits).

postings-pipeline turns raw job posting text into clean, deduplicated, structured records. It writes a seeded set of synthetic postings with the true field values and an answer key, cleans and deduplicates them, flags stale postings and exports the kept postings. The run command extracts with the regex baseline or with saved replies of two local models when it is given `--extract`.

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

![The demo page at desktop width](docs/screenshots/demo-desktop.png)

## What it is

Status: the schema, validator, generator, dedup, export, extraction (regex baseline, Ollama and replayed replies), the adapters and fetch command, the demo page and the reproduce check are built. The design is in docs/spec.md.

Demo: [docs/demo/index.html](docs/demo/index.html) (open it from the file system; the two screenshots in `docs/screenshots/` show the page at 1366 and 390 pixel widths).

## Check it

1. Install: `make setup`, then `. .venv/bin/activate` so that `postings-pipeline` and `python` in the steps below use that environment.
2. Run every check: `make all`. It runs ruff, ruff format, mypy in strict mode, the text check, pytest with a coverage floor of 90 percent and the reproduce check.
3. Write a data set: `make data OUT=DIR`. This runs `python -m postings_pipeline.generate --seed 1 --n 500 --out DIR`.
4. Run the pipeline: `postings-pipeline run --in DIR --out OUT_DIR`. The as-of date comes from `DIR/plan.json`; `--as-of YYYY-MM-DD` overrides it. A kept posting dated after the as-of date is an error. Add `--extract regex`, or `--extract llama3.2:3b --replies data/replies.jsonl`, to extract instead of reading the labels. State and cache rules are in [docs/run-details.md](docs/run-details.md).
5. Score extraction: `python scripts/eval.py DIR`, or `python scripts/eval.py DIR --replies data/replies.jsonl` for the saved model replies (no Ollama needed; they fit the seed 1 run of 500 postings). It prints precision and recall per field for the regex baseline, family A and family H apart.
6. Check the numbers quoted above: `make reproduce`. It rebuilds the seed 1 data in a temp folder, scores the saved replies and compares the block with the result. It needs no Ollama and no 100,000 posting run. It checks only the format of the benchmark rows in `docs/benchmark.md`, not the seconds.

More commands (record replies, benchmark, fixtures, demo build, dedup scoring, fetch) are in [docs/run-details.md](docs/run-details.md). The fetch command is run by hand, not by tests or CI, and sends at most one request per second. Fetch rules and the terms notes for each API are in that file and in [DATA.md](DATA.md).

## Limits

- The fetch command has not been run against the live Greenhouse, Lever or Ashby APIs. The readers are checked only on hand-written fixtures. No live API reply is covered by a test.
- The records come from templates and word lists written by hand. They say nothing about real postings.
- The validator checks the schema in [schemas/posting.schema.json](schemas/posting.schema.json) and two salary rules. It does not check that a company or a place exists.
- The regex baseline matches family A phrasings only. On family H it finds no field by design, and its default currency `USD` is the only value it returns there. `python scripts/eval.py DIR` prints both tables. With `--extract regex`, postings of family H and fetched postings find no work mode, fail the schema check, and are listed in `report.json` and not exported.
- The Lever reader takes the posted date from `createdAt`, which the Lever README field table does not list, so a live Lever run is not checked against the docs.
- The Greenhouse reader takes the posted date from `updated_at`, which moves on every edit, so on real data the stale and repost rules see edited postings as new.
- One bad posting rejects the whole batch. This is strict by design: nothing is written when any posting fails the reader.
- Lever paging is tested only with a fake fetcher. A Lever board with 5,000 postings or more fails with an error.
- Model rows of the benchmark replay saved replies. They do not time a live model.
- Dedup blocks on company and title, so a near duplicate with changed company or title text is missed. The generator plants such cases and the scoring script reports recall with and without them.
- Stale uses the posted date only. It does not know whether a posting is still open.
- Generated names can match a real business by chance.
- Text is decoded until it stops changing, at most 10 passes: entities are unescaped again and again, so a text that really shows `&amp;lt;` is read as `<`. Nesting deeper than 10 levels is left partly decoded. Characters of Unicode category Cf, such as the zero width space, are removed.
- A letter right after `<` starts a tag, so "a<b and c>d" loses the text between the signs. HTML comments, doctype and xml declarations are no longer stripped.
- Only Python 3.12 on one machine is tested.

All data in the repo is synthetic. Data from the `fetch` command is not, and stays outside the repo. See [DATA.md](DATA.md).

Learning and portfolio software, provided as is. It is not a hiring, legal or employment advice tool, and it gives no guarantee about the accuracy of any extracted field or duplicate decision.

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

Outside code contributions are not accepted. Bug reports by issue are fine. Third-party parts keep their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
