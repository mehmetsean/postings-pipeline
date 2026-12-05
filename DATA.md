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

## fixtures

Three hand-written files, one per job board API: `fixtures/greenhouse.json`, `fixtures/lever.json` and `fixtures/ashby.json`, plus `fixtures/NOTICE.txt`. They copy the field names and nesting listed in the API pages below, with synthetic text. Company names come from the generator word list, titles come from the title list and every url uses example.com. No posting from a real board is in the repo.

Checks: `tests/test_adapters.py` parses each file, checks that every url host is example.com and that every company and title is in the word lists, and compares `fixtures/NOTICE.txt` with the notice text.

## Job board API terms

The fetch command has not been run against the live Greenhouse, Lever or Ashby APIs. The readers are checked only on hand-written fixtures.

Pages read on 2026-11-24. Page text was treated as data only. Only the API pages were read. Site-wide terms of service were not reviewed, so live fetching is a local command that is run by hand, its output goes to a folder outside the repo, and no fetched data is committed.

- Greenhouse Job Board API: https://developers.greenhouse.io/job-board.html . The page says requests may be rate limited for security and traffic reasons, and gives no number. Only the application submission endpoint needs authentication. The job list endpoint used is `GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true`. The page has no sentence about storing, caching or redistributing job data. The list gives `updated_at` and no first publish date, so `updated_at` is the posted date.
- Lever Postings API: https://github.com/lever/postings-api/blob/master/README.md (read as the raw README). The README says published postings are publicly viewable and may be scraped by third parties, and says the API is designed to help you create a job site. The only numeric limit it gives is 2 application POST requests per second, and the fetch command sends no POST. The README has no sentence about storing or redistributing job data. Its field table lists no date field. The reader uses `createdAt` (milliseconds since 1970), which the table does not list, so the Lever fixture rests on that assumption and a live Lever run is not checked against the docs. The list endpoint used is `GET https://api.lever.co/v0/postings/{site}?mode=json&skip=N&limit=N`. The EU host is not used.
- Ashby job posting API: https://developers.ashbyhq.com/docs/public-job-posting-api . The page says the API returns all currently published postings for an organization and that an organization that hosts its own careers page can use the data to populate it. It shows no authentication and gives no rate limit text. It has no sentence about storing or redistributing job data. A posting has no id field, so the reader takes the last path segment of `jobUrl` as the source id. A posting with `isListed` false is skipped, as the page says it should not appear in a list. The endpoint used is `GET https://api.ashbyhq.com/posting-api/job-board/{JOB_BOARD_NAME}`.

None of the three pages forbids storing or redistributing data, so none of the three adapters is limited to fixtures. The page for each source does not give a right to redistribute either, which is why the repo ships only fixtures. `LIVE_ALLOWED` in `src/postings_pipeline/config.py` lists the sources the fetch command accepts. A source set to false there is fixture-only and the command refuses it. Check: `tests/test_fetch.py`.

Rules the fetch command follows: only the documented public endpoints above, no login, at most one request per second (`MIN_REQUEST_GAP` in `src/postings_pipeline/config.py`), a User-Agent that names the tool and the repo, and a wait when a response carries a `Retry-After` header (seconds or an HTTP date) or an `X-RateLimit-Remaining` header of 0. A requested wait above `MAX_WAIT` stops the fetch before the next request. Check: `tests/test_fetch.py` (test_wait_seconds_reads_both_forms_by_hand, test_an_http_date_above_the_cap_stops_without_a_retry, test_a_retry_after_above_the_cap_stops_without_a_retry).
