# postings-pipeline spec (v0.1)

Status: steps 1 to 7 of 8 in the build order are built: the schema, the validator, the NOTICE.txt writer, the generator with its tests, the Makefile and the CI workflow, then the normalizer, dedup with the repost and stale rules, the dedup scoring script, the export from generator labels, `report.json` and the CLI, then the extraction core: the provider interface and fake provider, the prompt, the reply parser and check, the retries, the SQLite cache, the regex baseline and `scripts/eval.py`, then the Ollama provider, the replay provider, the recorder, `scripts/record_replies.py`, the committed saved replies and `scripts/eval.py --replies`. Then step 5: extraction inside the run command (regex baseline or replayed model replies), the state file, idempotent reruns and `benchmarks/run.py` with its measured table. Then step 6: the `adapters` module with the Greenhouse, Lever and Ashby readers, the fixtures, the `fetch` command with its `fetch.py` module and the terms notes in DATA.md. Then step 7: `demo.py`, `make demo`, `docs/demo/index.html` and two screenshots. Every sentence about the other steps describes planned behavior or a planned result.

## Problem

postings-pipeline is planned to be one small, tested Python pipeline that turns raw job posting text into clean, deduplicated, structured records, and that measures how well a local language model and a plain regex baseline extract the fields. It is for learning and portfolio use. Check: `make all` is planned to end with a pass count, and `scripts/reproduce_readme.py --check` is planned to rebuild every number quoted in the README.

It is planned to do six jobs on seeded synthetic postings: normalize text, find exact duplicates, near duplicates and reposts, flag stale postings, extract fields, and export the result for a search app. The generator is planned to write the true labels too, so precision and recall are measured, not guessed.

## User and reader

- Reader: an engineer who reads the README, runs the demo and skims the tests in two minutes.
- User: a person who wants to see an LLM extraction step with a cache, a baseline and an evaluation script, on a laptop with no account and no network.
- Not the user: anyone who needs live postings, a hosted service, or a tool that makes hiring decisions.

## MVP scope (v0.1)

- Stack: Python 3.12 via uv, plain dataclasses, jsonschema, pytest, hypothesis, ruff and mypy strict on `src/`, in a small `src/` layout. httpx (the Ollama provider) and a CLI named `postings-pipeline` are built.
- Schema: `schemas/posting.schema.json` in this repo is the canonical copy (fields: id, title, company, location, remote_policy, seniority, salary_min, salary_max, currency, skills, years_experience, posted_date, source, url, description). Its SHA-256 is recorded in DATA.md. A test compares the parsed schema (keys, types, enums, required list, nullability) with a hand-written expected structure and checks the recorded hash. Any drift check against the search app copy belongs to the search app repo, not here.
- Validation: the validator uses jsonschema with a FormatChecker for date and uri, plus two extra rules the schema cannot hold: salary_min is at most salary_max, and salary_min and salary_max are both null or both set. Each rule has a test.
- Raw records: id, title, company, location, posted_date, source, url and description, as a job board API gives them. Extraction is planned to fill remote_policy, seniority, salary_min, salary_max, currency, skills and years_experience from the description.
- Generator: a seeded function makes N synthetic postings from word lists and templates. It writes `postings.jsonl`, `labels.jsonl` (true field values) and `plan.json` (answer key for planted cases, plus the as-of date). Synthetic ids look like `synthetic-000001` and urls use `example.com`.
  - One eval seed and size: seed 1 with N = 500 postings. The demo and the README use only this run. Dedup threshold tuning uses seed 2 with N = 500.
  - Two template families. Family A is the set of phrasings used while writing the regex baseline and the prompt. Family H is a held-out set with different phrasings for salary, years, seniority and skills, kept out of the regex patterns and the prompt text: both use family A phrasings or none. Every posting carries its family in `plan.json`.
  - Planted cases never overlap: exact duplicates, near duplicates (a few words changed, boilerplate added; some with changed title or company text, which land in another block and are marked "expected miss" in `plan.json`), reposts (same content, later posted_date, new id), stale postings (posted_date 61 or more days before the as-of date, no duplicate, at least one at exactly 61 days), one or more boundary postings at exactly 60 days (not stale, case `boundary_60`) and hard negatives (two postings with the same company and title but a different location and a different body, labeled "separate" in `plan.json`). Rates come from the plan.
  - `plan.json` fields: `as_of`, and one entry per posting with `id`, `family` (A or H), `case` (background, exact_duplicate, near_duplicate, repost, stale, boundary_60, hard_negative), `original` (id of the posting it copies, the partner id for a hard negative, else null), `age_days` (as-of date minus posted_date), `expected_miss` (true only for a near duplicate with changed title or company text), `expected_outcome` (keep, exact duplicate, near duplicate or repost; keep for an expected miss and for both hard negatives) and `expected_stale` (true or false). Every count in a test or script is derived from these entries.
  - Date rules: an exact or near duplicate copies the posted_date of its original. A repost has a posted_date later than its original and not after the as-of date. Every posting that is not a planted stale posting gets a posted_date 0 to 60 days before the as-of date, so only planted stale postings can be stale. The plan stores the as-of date and every test and script reads it from there.
  - Word lists: 200 invented company names and 250 titles (product 50,000). Pairs are drawn without replacement for every non-copy posting, so each background, stale, boundary and exact-original posting has its own (company, title) pair. The two members of a hard negative couple share one pair, drawn once. Copies reuse the pair of their original; a near duplicate with changed title or company text adds a word from a separate change word list that is in neither list, so it cannot equal another pair. A run with more non-copy postings than the product fails with a clean error. The benchmark uses a repeat mode (pairs drawn with replacement) because 100,000 is above the product; uniqueness holds only up to the product, and `docs/benchmark.md` says block size b is small by design (an average of about 2 at 100,000 postings). The repeat mode is off by default.
  - Generator tests (step 1): same seed gives the same bytes, every record validates, pairs of non-copy postings are unique apart from hard negative couples, the product of the list sizes is at least the largest eval size, the repeat mode is off by default, and `plan.json` has the fields above with ages that match the rules (non-stale postings 0 to 60, stale at least 61, at least one entry each at exactly 60 and exactly 61). The no-unplanted-links test needs the dedup rule and lives in step 2.
- Normalize (built): the normalizer applies Unicode NFKC, strips HTML tags and entities, collapses whitespace, trims company suffixes such as "Inc", normalizes location spellings from a small table, and makes a lowercase comparison copy. The raw text stays in the raw file. The clean text (not the lowercase copy) is the description that is exported.
- Dedup, repost and stale (built): one rule set, written below under Design choices, runs on the full set every run. Stale is a flag on a kept posting, not an outcome of its own.
- Extraction (built, called by the run command with `--extract`): a `Provider` interface has one method (`complete(prompt) -> str`). One provider is built, a fake provider with scripted replies, a call counter and an error when its replies run out. The prompt asks for JSON and carries `PROMPT_VERSION`. The reply parser strips a `<think>` block and takes the first JSON object. The reply check applies the schema rules for the seven extracted fields (enums, types, the years range, unique skills, extra keys refused) and the two salary rules. A bad reply is retried up to 2 times (at most 3 attempts). Each retry prompt is the first prompt plus the validation error of the previous attempt, with no sleeping. After the third bad reply the posting is marked failed with the last error as the reason, cut to 200 characters. A provider error (for example an exhausted fake) is not a bad reply: it is raised and nothing is cached. A regex baseline extracts the same fields. It was written from family A phrasings only. When no salary is found it returns currency `USD`, the same rule the prompt gives. A SQLite cache keyed by the SHA-256 of (model name, prompt version, clean text) stores the final outcome per key: the validated fields, or the failed reason. A warm rerun makes zero model calls, failed postings included. A stored row that fails a shape check is treated as a miss and asked again.
- Ollama provider (built, not run in CI or in tests): `OllamaProvider` posts to `/api/generate` on a base URL that must be `http://localhost` or `http://127.0.0.1` with an optional port. Any other host, scheme, user info, path or port above 65535 is a `ProviderError`, and each form has a test. The request sets stream false, the JSON format option, temperature 0 and `think` false (ADR 10). The client ignores proxy settings from the environment and does not follow redirects. A `<think>` block that still appears in a reply is stripped by the reply parser. A connection error, a timeout, a status other than 200 and a body without text in `response` are each a `ProviderError`. Unit tests use an httpx `MockTransport`. Models: `qwen3:8b` and `llama3.2:3b`. Tags, digests and versions are in docs/benchmark.md.
- Saved replies (built): `data/replies.jsonl` holds one line per attempt in call order, with fields model, prompt_version, posting_id, attempt (1 to 3), prompt_sha256 and reply. The replay provider is built with a model name and the loaded lines. It looks up the key (model, prompt SHA-256) and keeps a call count per key, so the n-th call for that key returns the n-th saved reply. Two models with the same prompt do not share replies. A missing entry is a `ProviderError`. A recorder wraps any provider and appends each attempt. `scripts/record_replies.py` records with Ollama (run by hand). `scripts/eval.py DIR --replies data/replies.jsonl` scores the saved replies with no Ollama, for family A and family H apart. The folder also holds `NOTICE.txt`.
- Export rules: every kept posting is exported, stale ones included (built, with generator labels in place of extraction). Exact duplicates and reposts and near duplicates are left out (built). A kept posting that has no labels, or whose record fails validation (for example a title or description longer than the schema allows), is left out and listed in report.json with its id and reason (built); a posting whose extraction failed is handled the same way, with the failure reason (built). Text is never truncated to fit; only the reason text is cut to 200 characters. When salary is null, currency is `USD`. Skills are lowercased, deduplicated and sorted. The export holds only schema fields; the stale flag and other pipeline data go to `report.json`.
- Report (built): `report.json` holds only outcome counts (kept, exact duplicate, near duplicate, repost, stale among kept) and the failed postings with reasons. Run counters (postings read, exported, failed) go to stdout, never into report.json, so a rerun report is byte-equal. Model calls, cache hits, the state comparison and timings go to stdout too (built).
- Incremental runs (built): only extraction is incremental. A state file (`state.json` in the output folder, or `--state PATH`) maps each exported posting id to the SHA-256 of its clean description (a posting that failed extraction or validation is not in the file, so it is not counted in any of the four counters), and the cache (`cache.sqlite` in the output folder, or `--cache PATH`, successes and failed outcomes) gives zero model calls for unchanged text. Normalize, dedup and the stale flag rerun on the full set every time. For fixed input, fixed as-of date and a warm cache, a rerun gives byte-equal export and report files and a stdout counter of zero model calls. The run command takes `--extract regex` or `--extract MODEL --replies FILE`; without `--extract` it exports the generator labels as before. A corrupt state file, a corrupt cache file, an unknown model or a text with no saved reply is a clean error and nothing is exported. `--state` and `--cache` must be different files, outside `--in`, and not named like an export or report file in `--out`; `--replies` and `--cache` are refused with `--extract regex`. A write error is a clean error with exit code 1. The cache file is created on the first stored answer, so a run that fails before that leaves none. The file format is in ADR 12.
- Adapters (built): `adapters.py` has Greenhouse, Lever and Ashby readers that turn a parsed API reply into raw posting dicts (the company name is passed in, because the list replies do not carry it). They are tested on tiny hand-written fixtures in `fixtures/` with synthetic text. Ids are `<source>-<source id>` lowercased, with characters outside a to z, 0 to 9 and the dash turned into a dash, cut to fit `^[a-z0-9-]{8,64}$`, with a hash suffix when the id is cut, when characters were replaced or when it is shorter than 8 characters. A missing field, a wrong type, a bad date or a repeated id is a clean error that names the source and the job number. The live fetch command `postings-pipeline fetch --source S --board TOKEN --company NAME --out DIR` (built, off in tests and CI) requires `--out`, refuses any path that resolves inside the repo (also through a symlink, and also when `postings.jsonl` in the folder is a link into the repo), sends at most one request per second (`MIN_REQUEST_GAP`), names the tool and the repo in the User-Agent, waits on `Retry-After` and on a `X-RateLimit-Remaining` of 0, and writes only `postings.jsonl`. Docs use placeholder board tokens such as `example-board`. The ADR is ADR 13.
- Export files (built, with the generator labels as a stand-in for extraction): an Elasticsearch bulk NDJSON file and a static JSON file for a browser demo. In the bulk file each action line is `{"index":{"_id":"<id>"}}` with no index name, followed by the document line. The static file is a top-level JSON array of schema records. The export folder also holds `report.json` and `NOTICE.txt`. The `postings-pipeline run` command reads a generator folder and writes these files.
- Notices: data files stay pure JSONL or JSON. A `NOTICE.txt` with the license text is written in the generator output folder. It is built for the export, saved replies and adapter fixtures folders (one per folder) and the demo folder. The demo footer carries the notice. A folder written by the fetch command has no notice file, because its data is not synthetic.

## Non-goals

- No real posting text in the repo, the tests or the demo. Live fetches stay local and out of git.
- No scraping of a site that has no documented public API or that forbids it. No login, no browser automation against job sites.
- No search, ranking or user interface (a separate app owns that).
- No training or fine-tuning, no hosted LLM calls in v0.1.
- No claim about users, scale beyond the measured sizes, or accuracy on real postings.
- No scoring of people, no resume matching, no hiring advice.
- No outside code contributions.

## Build order

Eight steps with a rough size in lines of code and tests (data files not counted). Steps 1 and 2 give a walking skeleton that runs end to end on a small set.

1. Scaffold and generator (built). Makefile (setup, lint, types, test, all), CI workflow, LICENSE, THIRD_PARTY_NOTICES.md, DATA.md with the schema hash, NOTICE.txt writer, schema, validator, generator with both template families, hard negatives, expected misses, boundary postings and the plan file, and the generator tests listed under Generator (determinism, validity, unique pairs, plan fields and ages).
2. Normalize, dedup, dedup scoring, minimal export and CLI (built, about 950 lines, so three commits: normalize and dedup; scoring; export, report and CLI). Normalizer, dedup, repost rules and stale flag, the no-unplanted-links test (the rule on the full eval set links only pairs the plan lists, and no hard negative, stale or boundary posting is linked), `scripts/eval_dedup.py` (precision with the hard negatives included, recall with and without expected misses, threshold tuning on seed 2, the tuned value stored as one config constant), bulk and static export using the generator labels as a stand-in for extraction, `report.json`, and the `postings-pipeline` CLI.
3. Extraction core (built). Provider interface, fake provider, reply check, retries with the error in the retry prompt, cache of final outcomes (including failed), regex baseline, `scripts/eval.py` printing family A and family H separately.
4. Ollama provider and saved replies (built, about 400 lines). The provider, its host check, the replay provider (key: model and prompt hash), and every model attempt saved in order to a small committed JSONL file (fields as listed under Extraction) so model precision and recall can be rebuilt without Ollama.
5. Incremental runs and benchmark (built). State file, idempotent reruns, `benchmarks/run.py` on 100,000 synthetic postings.
6. Source adapters (built, about 600 lines). Three readers on fixtures, the live fetch command, DATA.md terms notes.
7. Demo page (built). `make demo`, the static page, a hand-written inline SVG diagram in place of Mermaid (the page makes no external call), the browser check.
8. README, `scripts/reproduce_readme.py` (fresh cache in a temp folder), two screenshots, final ADR text (about 400 lines).

## Data flow

1. The generator (or an adapter) writes raw postings as JSONL.
2. The normalizer makes a clean text copy and a comparison key.
3. Dedup gives each posting one outcome: keep, exact duplicate, near duplicate or repost. A kept posting also gets a stale flag.
4. Extraction fills the fields of every kept posting, stale or not, cache first (the cache holds final outcomes, failed ones too).
5. The exporter validates every record, writes the bulk file and the static JSON, and the report counts outcomes, stale flags and failed postings.

```mermaid
flowchart LR
  G[Seeded generator or ATS adapter] --> N[Normalize]
  N --> D[Dedup, repost, stale flag]
  D --> X[Extract: regex or LLM provider]
  C[(SQLite cache)] <--> X
  X --> V[Validate]
  V --> E[Bulk NDJSON and static JSON]
  G --> L[labels.jsonl and plan.json]
  L -.-> EV[eval and dedup scoring]
  X -.-> EV
```

Modules: `generate`, `normalize`, `dedup`, `scoring`, `load`, `pipeline`, `export`, `report`, `cli`, `provider`, `prompt`, `reply`, `outcome`, `cache`, `extract`, `baseline`, `evaluate`, `replay`, `record`, `state`, `adapters` and `fetch` are built. Each takes plain dicts or small dataclasses and returns the same. No module imports the CLI (a test checks this). No module in `src` other than `provider` imports httpx or the Ollama class (a test checks this).

## Design choices and trade-offs

Let n be the number of postings, L the words in a posting, b the size of the largest block, k the number of MinHash functions.

- Near duplicate search.
  - (a) All pairs with word-shingle Jaccard: O(n^2 L). Benchmark reference at small n only.
  - (b) MinHash with locality sensitive hashing: O(n L k) signatures, approximate, two extra settings (bands, rows). Optional comparison if time allows.
  - (c) Chosen: block on the normalized (company, title) key, then 3-word shingle Jaccard inside each block, threshold 0.8 as the start value, then tuned on seed 2 and reported. The tuned value is one config constant (`DEDUP_THRESHOLD` in `src/postings_pipeline/config.py`) used by the rule, the tests and the benchmark; `scripts/eval_dedup.py` prints it and fails when the constant differs from the tuned value. Cost O(n L) for blocks plus O(sum of b^2 L). Trade-off: a near duplicate whose title or company text changed lands in another block and is missed. The benchmark measures this loss against (a).
- Exact duplicate: the rule uses the SHA-256 of the comparison key plus the lowercase clean description. posted_date is left out of the hash, so a repost is also an exact hash match. The text is compared on a hash match.
- Outcome rule (built: one precedence order, same on every run):
  1. Link two postings if their exact hashes match or their blocked Jaccard is at least the threshold constant. Hard negatives share a block but differ in body, so they stay below the threshold on the eval and tuning runs. The rule takes connected components, so a chain A~B, B~C is one group.
  2. In each group the rule keeps the earliest posting by posted_date, then id.
  3. Every other member with a later posted_date than the kept one is a repost, whether the match was exact or near.
  4. Every other member with the same posted_date is an exact duplicate if its hash matches the kept one, else a near duplicate.
  5. Stale is a flag on a kept posting, not an outcome: the flag is set if as-of date minus posted_date is more than 60 days (exactly 60 is not stale). A stale posting is still exported, and the stale count goes to report.json. The as-of date is passed in, never read from a clock.
- LLM or regex: the baseline is the floor. The model is not assumed to win. `scripts/eval.py` prints the baseline for family A and family H apart, and for any provider passed in code. The README is planned to quote the family H numbers once `scripts/reproduce_readme.py` rebuilds them.
- Provider interface (built): one method, so Ollama, fake and a later remote class are interchangeable. The fake provider, the Ollama provider and the replay provider are built.
- Cache (built): SQLite keyed by model, prompt version and content hash, storing the final outcome (fields, or "failed after 3 attempts" with the reason). A prompt change needs a version bump by hand; a test checks that two versions do not share a key.
- Retries (built): at most 2 (3 attempts), with no sleeping. The retry prompt adds the validation error of the previous attempt. A failed posting is cached as failed. Failed postings are counted in report.json with their reason (built), so a failed posting is never dropped silently.

Metrics (built, defined in the `scripts/eval.py` header):
- A field counts as correct on exact match with the label after the clean-text rule. A null label matched by a null prediction is correct.
- Precision is correct non-null predictions over non-null predictions. Recall is correct non-null predictions over non-null labels. A ratio with an empty denominator prints n/a.
- Skills use micro precision and recall over lowercased skill strings across all postings.
- Salary compares integers, so "$120k" equals 120000.
- A failed posting counts as all-null predictions, so it lowers recall.

Constraints: it is planned to run on a laptop with no accounts and small default data so `make all` stays fast. The test suite blocks sockets with an autouse fixture (built). Model tests use the fake provider and an httpx mock transport (built), and Ollama never runs in tests or CI.

## Benchmark plan (built)

The script is `benchmarks/run.py` and the measured table is in `docs/benchmark.md`.

- Data: 100,000 synthetic postings from the seeded generator in repeat mode (pairs repeat, see Generator), written to an untracked scratch folder outside the repo. `docs/benchmark.md` states the average and largest block size.
- Question 1, dedup: blocking plus Jaccard against all pairs, on a 5,000 sample (all pairs on 100,000 is too slow), then blocking alone at 100,000. The script prints the largest block size b. A check runs first: exact duplicate sets must match, else no timing is printed. For near duplicates the script prints the recall gap and still prints timing. Planted near duplicates with changed title or company text make the gap visible.
- Question 2, normalize and exact dedup at 100,000. Baseline: one plain loop that lowercases, collapses whitespace, hashes with SHA-256 and fills a dict, with no HTML strip or NFKC. Candidate: the pipeline code path. The script prints that the baseline does less work.
- Question 3, extraction: regex throughput at 100,000. Each model is timed on a 200 posting sample (postings per minute), cache cold and warm. The model rows replay the saved replies, so they time the pipeline and the cache, not a live model.
- Measures: wall time, postings per second, and peak memory from `ru_maxrss`, which is bytes on macOS and kilobytes on Linux, so the script converts by platform and runs each method in its own subprocess.
- Output: `docs/benchmark.md` with the table, the exact commands and a machine line (OS, CPU, RAM, Python). The Ollama version and model tags are in the accuracy section of the same file. The README quotes only numbers the scripts print and says they come from one Mac.
- The result is published whichever way it goes.

## Test plan

The step 1 tests (schema, validator, notice, generator, text check), the step 2 tests (normalizer, dedup, links, scoring, loader, export, pipeline, CLI), the step 3 tests (fake provider, prompt, reply parser and check, retries, cache, regex baseline, metrics, family loader), the step 4 tests and the step 5 tests (run command with extraction, state file, benchmark helpers) and the step 6 tests (readers, ids, live fetch command with a fake fetcher and a fake clock) exist today. Every test below not marked built is planned.

- Unit (pytest) is planned to cover: each normalizer rule (built), shingle and Jaccard on hand-made strings (built), outcome rule cases (exact, near, repost, chain A~B~C, tie on posted_date broken by id) (built), stale flag at 60 and 61 days (built), a stale posting still exported (built), reply parser (built), retry count (built), cache key (built), regex patterns (built), schema and the two salary rules (good and bad records) (built), date and uri format checks, adapter id pattern (built), Ollama host refusal (built), bulk file format (alternating `{"index":{"_id":"<id>"}}` action lines and document lines, no index name, one final newline), static file is a top-level array (the bulk and static checks are built), a record with an over-long title left out with its reason and not truncated (built; an over-long description is the same schema check), report.json has no run counters (built), replay provider returns the n-th saved reply for the n-th call of one (model, prompt hash) key, errors on a missing entry, and keeps two models with the same prompt apart (built), the retry prompt contains the previous validation error (built), metric definitions on hand-derived tables (built).
- Property-based (hypothesis) tests are planned to check that:
  - the normalizer is idempotent and never raises on any text (built);
  - Jaccard is symmetric, between 0 and 1, and 1 for equal sets (built);
  - dedup is stable under input order: shuffling gives the same outcomes (built);
  - the generator gives the same bytes twice for one seed, and every record validates (built);
  - a rerun with the same input, as-of date and cache gives byte-equal output and zero model calls (built, as a CLI test on the eval run);
  - the model calls of a rerun after some descriptions changed equal the number of new clean texts (built);
  - a saved state loads back unchanged and its compare counts add up (built);
  - the cache returns the stored outcome with no provider call the second time (built).
- Regression (built): on the eval run (seed 1, N = 500) the report equals the counts derived from `plan.json`: exact duplicates and reposts as planned, near duplicates as planned minus the expected misses, kept as planned plus the expected misses, stale among kept as the entries with expected_stale true. Each count is above zero, including the expected misses and the hard negatives. The no-unplanted-links test runs on the full set of both seeds. Dedup precision (hard negatives included) and recall are asserted above floors set after the first measured run, with measured values printed by `scripts/eval_dedup.py`.
- Mutation-style tests (built): remove one planted exact duplicate and its count falls by one; remove one expected-miss near duplicate and the near count is unchanged while kept falls by one; move the stale limit from 60 to 59 days and the stale count rises by the number of postings at exactly 60 days; move it to 61 and the stale count falls by the number at exactly 61 days.
- Extraction tests (built) use the fake provider with scripted replies: valid JSON, invalid then valid, always invalid (failed after 3 attempts with a reason, stored in the cache as failed, and a warm rerun makes zero calls), valid JSON with a wrong enum value (rejected), thinking block before JSON (stripped). A failed posting is left out of the export and listed in report.json with its reason (built).
- Adapter tests (built) parse each fixture, reject a fixture with a missing field with a clean error, check that fixture urls use `example.com` only and company names come from the generator word list (set membership checks), run the adapter output through the pipeline, and include a hypothesis test that a reader raises only its own error on any JSON. Live fetch tests (built) use a fake fetcher and a fake clock, never a socket: missing `--out` fails, a path inside the repo (also through a symlink) is refused, requests are at least `MIN_REQUEST_GAP` apart (also as a hypothesis test), and `Retry-After`, a 429 and a remaining count of 0 are waited.
- Reproduce script: `scripts/reproduce_readme.py --check` is planned to rebuild the accuracy and dedup numbers exactly from the seeded generator and the saved replies, with no Ollama and no 100,000 run. Timing and memory lines are planned to be read from docs/benchmark.md and checked for presence and format only. The script is planned to use a fresh cache in a temp folder, so a stale cache cannot hide a difference. A negative case in the same script is planned to change one README number and expect `--check` to fail.
- Lint: ruff, `mypy --strict` on `src/`, a dash check and a banned word check over docs (built).
- Local full check: `make all` runs every command CI runs (built).

## Demo plan

`make demo` generates the eval run (seed 1, N = 500), runs the pipeline with the regex baseline and the saved model replies, and writes `docs/demo/index.html`: the run report (counts by outcome), precision and recall per field for baseline and models (family A and H apart), one near duplicate pair with the matched shingles, and the benchmark table. Plain CSS design tokens, works on a phone, keyboard reachable, no external calls. The page says "synthetic data" and its footer carries the license notice and the disclaimer. Two PNG screenshots are under `docs/screenshots/`, taken with `tools/browser-check --shot`, under 300 KB each, cleaned with `python3 scripts/png_meta.py strip`. The browser check printed `RESULT: PASS` at desktop and phone widths.

## DATA.md and ATS API terms plan

- DATA.md says: all data is synthetic from the seeded generator; word lists and templates are written by hand; no real posting text is used; company names are invented; the schema SHA-256.
- Before the adapters step, the terms of the Greenhouse Job Board API, the Lever Postings API and the Ashby job posting API were read and summarized in DATA.md with page address and date read (built). Only documented public endpoints are used, no login, at most one request per second (set in code and tested), a User-Agent that names the tool and the repo, and respect for rate limit headers. If a term forbids storing or redistributing data, that adapter stays fixture-only.
- Live fetch output goes to the folder given by `--out` and never into git.
- Fixtures are hand-written to match field names and nesting, with synthetic text.

## License

All rights reserved by Mehmet Tuzunkan. LICENSE is an exact copy of prompts/LICENSE_TEMPLATE.txt with YEAR set to the year the repo is created. Package metadata: license = "LicenseRef-Proprietary", license-files = ["LICENSE"], no OSI classifiers. README License section: "All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan". Outside code contributions are not accepted; bug reports by issue are fine. No CONTRIBUTING.md. Generated file sets carry the notice in NOTICE.txt. Dependencies and the Ollama models keep their own licenses, listed in THIRD_PARTY_NOTICES.md from installed metadata and the model cards.

## Liability

Learning and portfolio software, provided as is. It is not a hiring, legal or employment advice tool, and it gives no guarantee about the accuracy of any extracted field or duplicate decision. Extraction output can be wrong and must not be used to judge a person or a company. All demo postings are synthetic. README and demo carry this notice.

## Honest limits

- Accuracy numbers come from synthetic postings written from templates. Family H is planned to reduce template leakage; no leakage measurement exists yet. Real text may differ.
- Model results depend on the model tag, the prompt version and the Mac.
- Near duplicate blocking misses pairs whose company or title text differs.
- The stale rule uses posted_date only; it does not know whether a posting is still open.
- Throughput and memory describe one Mac and the stated sizes.
- Similar projects are not compared in v0.1.

## ADR list

Each ADR is a short file in docs/adr, written when the feature is built. ADRs 1 to 14 are written.

1. Python 3.12 with uv, mypy strict, small modules with plain dict inputs.
2. The posting schema in this repo is the only export shape; pipeline flags live in report.json.
3. Synthetic data from a seeded generator with two template families, labels and a plan file that marks expected misses and hard negatives.
4. Dedup by exact hash and blocked Jaccard with one tuned threshold constant, linked into connected components, with the outcome precedence rule; all pairs and MinHash are reference options.
5. Repost and stale rules: earliest kept, strict 60 day limit, injected as-of date, stale as a flag on kept postings that are still extracted and exported, with the count in report.json.
6. Provider interface with a fake provider; no direct import of a provider in the pipeline.
7. Reply checked against the schema rules, at most 2 retries with the validation error in the retry prompt; failed postings are never truncated and are left out of the export and listed with a reason.
8. SQLite cache keyed by model, prompt version and content hash, storing final outcomes including failed ones.
9. Regex baseline reported next to every model result, with held-out family numbers.
10. Ollama provider limited to loopback, with the JSON format, temperature 0 and thinking off.
11. Every model attempt saved in call order, and a replay provider keyed by model and prompt hash.
12. Only extraction is incremental; normalize, dedup and stale rerun on the full set, a state file records the hashes, and reruns are idempotent.
13. Adapters read only documented public APIs, fixture-tested, live fetch outside git.
14. The benchmark checks exact duplicate equality before it prints timings.
