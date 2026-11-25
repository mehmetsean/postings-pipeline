# postings-pipeline

Status: steps 1 to 3 of 8 are built: the posting schema, the validator with its two extra rules, the NOTICE.txt writer, the seeded synthetic generator (two template families, labels, answer key), the text check, the normalizer, dedup with repost and stale rules, the dedup scoring script, the loader, the export (bulk NDJSON and static JSON), `report.json` and the `postings-pipeline` command, then the extraction core: the provider interface with a fake provider, the prompt, the reply check, retries, a SQLite cache of final outcomes, a regex baseline and the scoring script. The Ollama provider, saved model replies, extraction inside the export, adapters, the benchmark and the demo are planned and are not built. The export uses the generator labels in place of extraction. The planned design is in [docs/spec.md](docs/spec.md).

postings-pipeline is planned to turn raw job posting text into clean, deduplicated, structured records and to measure how well a local language model and a plain regex baseline extract the fields. Today it writes a seeded set of synthetic postings with the true field values and an answer key, cleans and deduplicates them, flags stale postings, and exports the kept postings. A regex baseline and a scoring script for extraction exist; no language model is wired in yet.

## Check what exists today

1. Install: `make setup`
2. Run the checks: `make all`
3. Write a data set: `make data OUT=DIR`. This runs `python -m postings_pipeline.generate --seed 1 --n 500 --out DIR`.
4. Run the pipeline: `postings-pipeline run --in DIR --out OUT_DIR`. The as-of date comes from `DIR/plan.json`; `--as-of YYYY-MM-DD` overrides it.
5. Score extraction: `python scripts/eval.py DIR`. It prints precision and recall per field for the regex baseline, family A and family H apart. The metric definitions are at the top of the script.
6. Score dedup: `make eval-dedup`. It tunes the threshold on seed 2, checks it against `DEDUP_THRESHOLD` in `src/postings_pipeline/config.py`, and prints precision and recall on the seed 1 run, with and without the expected misses.

`make all` runs ruff, ruff format, mypy in strict mode, the text check (no em dash, no en dash, no hidden characters, no banned words in docs) and pytest with a coverage floor of 90 percent. The generator writes `postings.jsonl`, `labels.jsonl`, `plan.json` and `NOTICE.txt` into DIR. Same seed, same bytes. The pipeline writes `bulk.ndjson`, `postings.json`, `report.json` and `NOTICE.txt` into OUT_DIR. The same input and as-of date give byte-equal files.

## Limits

- The records come from templates and word lists written by hand. They say nothing about real postings.
- The validator checks the schema in [schemas/posting.schema.json](schemas/posting.schema.json) and two salary rules. It does not check that a company or a place exists.
- Dedup blocks on company and title, so a near duplicate with changed company or title text is missed. The generator plants such cases and the scoring script reports recall with and without them.
- The regex baseline matches family A phrasings only. On family H it finds no field by design, and its default currency `USD` is the only value it returns there. `python scripts/eval.py DIR` prints both tables.
- Stale uses the posted date only. It does not know whether a posting is still open.
- Generated names can match a real business by chance.
- Only Python 3.12 on one machine is tested.

All data is synthetic. See [DATA.md](DATA.md).

`scripts/reproduce_readme.py` does not exist yet. No number in this README needs it at this step.

Learning and portfolio software, provided as is. It is not a hiring, legal or employment advice tool, and it gives no guarantee about the accuracy of any extracted field or duplicate decision.

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

Outside code contributions are not accepted. Bug reports by issue are fine. Third-party parts keep their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
