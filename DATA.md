# Data

All data in this repo is synthetic. The only committed data file is `data/replies.jsonl` (see below). The generator writes the posting files into a folder you choose. Word lists and templates are written by hand in `src/postings_pipeline/words.py` and `src/postings_pipeline/templates.py`. No real posting text is used. Company names are invented, and generated names can match a real business by chance. Location names are real public place names with no link to any employer.

License: all rights reserved, same as the rest of the repository. Every folder the generator writes holds a `NOTICE.txt` with the same notice.

## schemas/posting.schema.json

The canonical posting record shape for this repo. It was copied from `data/schema/posting.schema.json` in mehmetsean/postings-search at commit 0f5855e2e1c9c7112581d4639345fd1cb29de1a7. Check: `gh api repos/mehmetsean/postings-search/contents/data/schema/posting.schema.json?ref=0f5855e2e1c9c7112581d4639345fd1cb29de1a7 --jq .sha` prints the git blob hash `git hash-object schemas/posting.schema.json` prints for this copy.

SHA-256 of schemas/posting.schema.json: eae827d4788a86587cd471cb9824a307f5346ba51271ef068ccdcbb32c914ed4

Check: `shasum -a 256 schemas/posting.schema.json`. The hash is a record. `tests/test_schema.py` compares it with the file.

## Generator output

Run `make data OUT=DIR`, or `python -m postings_pipeline.generate --seed 1 --n 500 --out DIR`. The folder holds four files.

- `postings.jsonl`: raw fields (id, title, company, location, posted_date, source, url, description). Ids look like `synthetic-000001` and urls use example.com.
- `labels.jsonl`: the true values of remote_policy, seniority, salary_min, salary_max, currency, skills and years_experience. Currency is USD when the salary is null.
- `plan.json`: the as-of date and, for each posting, its template family (A or H), its case, the posting it copies or is paired with, its age in days, whether a dedup rule is expected to miss it, the expected outcome and whether it is expected to be stale.
- `NOTICE.txt`.

Template family A holds the phrasings the regex baseline matches. Family H holds different phrasings for salary, years, seniority, work mode and skills, and no regex pattern or prompt text is taken from it. Check: `python scripts/eval.py DIR` prints a family H table, and `test_regex_family_a_is_scored_apart_from_family_h` in `tests/test_evaluate.py` asserts that the baseline finds no work mode, level, years or skills there.

Eval run: seed 1 and 500 postings. Dedup threshold tuning: seed 2 and 500 postings. The as-of date is stored in `plan.json`.

Checks: `tests/test_generate.py` derives every count from `plan.json` and compares it with the planted counts, which `planted_counts` computes from the size and which the test also states as literals for 500 postings.

## Pipeline output

`postings-pipeline run --in DIR --out OUT_DIR` reads a generator folder and writes four files.

- `bulk.ndjson`: an action line `{"index":{"_id":"<id>"}}` and a document line for each exported posting.
- `postings.json`: the same postings as a top-level JSON array of schema records.
- `report.json`: outcome counts and the postings that were left out with a reason.
- `NOTICE.txt`.

The values of remote_policy, seniority, salary, currency, skills and years_experience come from `labels.jsonl` unless the run command gets `--extract`; then they come from the regex baseline or from the saved replies. Checks: `tests/test_pipeline.py` and `tests/test_cli.py` compare the report with counts derived from `plan.json`.

## data/replies.jsonl

The saved replies of two local models for the seed 1 run of 500 postings (synthetic data), one line per model attempt in call order. Fields: model, prompt_version, posting_id, attempt (1 to 3), prompt_sha256 and reply. `data/NOTICE.txt` carries the same notice as the other data folders. Model tags, digests, the Ollama version and the measured numbers are in [docs/benchmark.md](docs/benchmark.md).

The replies are text written by third-party models. Those models keep their own licenses, and the repository license does not cover them. Check: `ollama show qwen3:8b --license` and `ollama show llama3.2:3b --license`. Built with Llama: the `llama3.2:3b` replies come from a model under the Llama 3.2 Community License.

Make the file again: `python scripts/record_replies.py DIR --model llama3.2:3b --model qwen3:8b`, with DIR from `make data OUT=DIR` and Ollama running on localhost. Replies can differ between runs and machines, so a new file can give other numbers.

Checks: `tests/test_saved_replies.py` reads the committed file. It checks that every first prompt hash matches the prompt built from the posting text of the seed 1 run, that attempts are numbered in order, that each model has replies for all 500 postings, and that the numbers in docs/benchmark.md equal what `scripts/eval.py` prints for the file.
