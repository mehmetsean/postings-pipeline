# postings-pipeline

Status: step 1 of 8 is built: the posting schema, the validator with its two extra rules, the NOTICE.txt writer, the seeded synthetic generator (two template families, labels, answer key) and the text check. Normalizing, dedup, extraction, export, adapters, the benchmark and the demo are planned and are not built. The planned design is in [docs/spec.md](docs/spec.md).

postings-pipeline is planned to turn raw job posting text into clean, deduplicated, structured records and to measure how well a local language model and a plain regex baseline extract the fields. Today it can write a seeded set of synthetic postings together with the true field values and an answer key for planted duplicates, reposts and stale postings.

## Check what exists today

1. Install: `make setup`
2. Run the checks: `make all`
3. Write a data set: `make data OUT=DIR`. This runs `python -m postings_pipeline.generate --seed 1 --n 500 --out DIR`.

`make all` runs ruff, ruff format, mypy in strict mode, the text check (no em dash, no en dash, no hidden characters, no banned words in docs) and pytest with a coverage floor of 90 percent. The generator writes `postings.jsonl`, `labels.jsonl`, `plan.json` and `NOTICE.txt` into DIR. Same seed, same bytes.

## Limits

- The records come from templates and word lists written by hand. They say nothing about real postings.
- The validator checks the schema in [schemas/posting.schema.json](schemas/posting.schema.json) and two salary rules. It does not check that a company or a place exists.
- Generated names can match a real business by chance.
- Only Python 3.12 on one machine is tested.

All data is synthetic. See [DATA.md](DATA.md).

`scripts/reproduce_readme.py` does not exist yet. No number in this README needs it at this step.

Learning and portfolio software, provided as is. It is not a hiring, legal or employment advice tool, and it gives no guarantee about the accuracy of any extracted field or duplicate decision.

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

Outside code contributions are not accepted. Bug reports by issue are fine. Third-party parts keep their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
