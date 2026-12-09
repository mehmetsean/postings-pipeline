# postings-pipeline in two minutes

## What it does

It takes raw job posting text and turns it into clean, deduplicated records that match one JSON schema. It also measures how well field extraction works, with a plain regex baseline next to two local language models, so a model number is never shown alone.

All data in the repo is synthetic. A seeded generator writes the postings together with the true field values and an answer key, so precision and recall are measured against known answers.

## How it works

1. `generate` writes postings, labels and a plan file. Two template families: family A is the one the regex baseline was written against, family H is held out.
2. `normalize` cleans the text (Unicode, HTML tags and entities, company suffixes, place names).
3. `dedup` finds exact duplicates, near duplicates (Jaccard on word shingles inside company and title blocks) and reposts, and flags stale postings by posted date.
4. `extract` fills salary, work mode, seniority, skills and years, with the regex baseline or with saved model replies. Replies are checked against the schema, retried at most twice, and cached in SQLite.
5. `export` writes an Elasticsearch bulk file, a static JSON file and `report.json`. A state file gives new, changed, unchanged and removed counts between runs.

Readers for the Greenhouse, Lever and Ashby job board APIs exist but are only tested on hand-written fixtures.

## Run it

Needs Python 3.12 and uv.

```
make setup
. .venv/bin/activate
make all
make data OUT=/path/to/data
postings-pipeline run --in /path/to/data --out /path/to/out --extract regex
python scripts/eval.py /path/to/data --replies data/replies.jsonl
```

`make all` runs ruff, mypy in strict mode, a text check, pytest with a 90 percent coverage floor and `make reproduce`, which rebuilds the numbers table in the README and fails if it differs. No Ollama and no network are needed: model results replay saved replies from `data/replies.jsonl`.

## What it shows

- On the seed 1 run of 500 postings, the regex baseline is perfect on family A and finds nothing on family H. The smaller model drops on family H, the larger one does not. The table is in the README and is checked by `make reproduce`.
- Dedup on the same run: precision 1.0, recall 0.93. The missed links are the planted near duplicates with changed company or title text, which the blocking rule cannot see by design.
- A design that is honest about limits: every result is tied to a script, and the README lists what is not tested (no live API run, synthetic text only, one machine).

Design notes are in `docs/spec.md` and the 15 decision records in `docs/adr`.
