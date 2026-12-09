# Changelog

## 0.1.0 (not released yet)

- Scaffold: pinned stack, license fields, Makefile, CI workflow, text check.
- Posting schema, validator with two extra rules, NOTICE.txt writer.
- Seeded generator with two template families, labels and a plan file.
- Normalizer, dedup with repost and stale rules, dedup scoring and threshold tuning.
- Loader, bulk and static export, report.json and the postings-pipeline command.
- Extraction core: provider interface, fake provider, prompt, reply check, retries, SQLite cache, regex baseline and the extraction scoring script.
- Ollama provider limited to localhost, replay provider, recorder, saved replies of two local models and `scripts/eval.py --replies`.
- Run command with `--extract` (regex or replayed model replies), state file of content hashes, idempotent reruns, extraction failures in `report.json`, `benchmarks/run.py` and its measured table.
- Greenhouse, Lever and Ashby readers with hand-written fixtures, the `fetch` command (one request per second, refuses paths inside the repo) and the API terms notes in DATA.md.
- README notes on how removed, changed and model calls are counted.
- Demo page: `make demo`, `docs/demo/index.html` with `NOTICE.txt`, tests for the generator, two screenshots.
- `scripts/reproduce_readme.py --check`, `make reproduce` and a numbers block in the README that the script rebuilds.
- README final pass: why, numbers, limits, and exact wording for removed, changed and model calls.
- The demo and the benchmark name model cache files by the SHA-256 of the model name. Old cache files named by model (such as `cache-qwen3-8b.sqlite`) are no longer read and can be deleted.
- The fetch command reads `Retry-After` as seconds or an HTTP date and stops when the wait is above `MAX_WAIT`.
- The demo, reproduce, generate, record and benchmark commands print one error line with exit code 1 instead of a traceback. File names in error messages show control characters as escapes.
- Error, progress and success lines also escape control characters in typed paths, posting ids, source, job and model names and Ollama error text. Shortened values stop before an escape, never inside one. In the demo and the reproduce check, a failed read says cannot read and a failed write says cannot write.
