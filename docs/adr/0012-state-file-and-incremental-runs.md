# ADR 12: State file and incremental runs

Status: accepted.

Context: a rerun on unchanged input must make no model call and must write the same bytes. Only extraction costs time or money. Normalize, dedup and the stale flag are cheap and depend on the whole set, so a changed posting can move another posting from kept to duplicate.

Options:

- Skip every step for a posting whose text did not change: dedup and stale then read old decisions, which go wrong when a neighbor changes or the as-of date moves.
- Rerun normalize, dedup and stale on the full set every time, and make only extraction incremental through the cache of ADR 8.
- Keep the old output and patch it: no single place to check that the result equals a full run.

Decision: the second option. A state file maps each exported posting id to the SHA-256 of its clean description. A posting that failed is not in the file. It is JSON with a version number and a `hashes` object, sorted by id, written through a temporary file and a rename. The state file does not decide what to extract: the cache does, keyed by model, prompt version and clean text. The state file is the record of the last run. The run compares it with the new hashes and prints how many postings are new, changed, unchanged and removed. A missing state file is an empty state. A file that is not UTF-8 or not valid JSON, has duplicate keys, other keys, another version or a hash that is not 64 lowercase hex digits stops the run with a clean error before anything is written. The state file lives in the output folder as `state.json`, or at the path given by `--state`. The cache lives in `cache.sqlite` there, or at `--cache`.

Counters (model calls, cache hits, the state comparison, seconds) go to stdout only. `report.json` holds outcome counts and failed postings, so a rerun with the same input, as-of date and warm cache gives byte-equal export and report files.

Consequence: tests check a warm rerun for byte-equal files and zero model calls, a changed text for one new call, and every corrupt state form for its error text. A run that stops on a provider error writes no export, no report and no state file; the cache may hold the outcomes stored before the error. The state file is a record, not a lock: two runs at once on one folder are not supported. The demo and the benchmark open a model cache only when the file sits directly in its folder, and every cache refuses a path that is a symlink. A symlink placed between that check and `sqlite3.connect` cannot be fully excluded, because sqlite3 cannot open a file by descriptor; placing one needs write access to the local work folder.
