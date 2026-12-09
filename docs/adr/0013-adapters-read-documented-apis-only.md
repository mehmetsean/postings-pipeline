# ADR 13: Adapters read documented public APIs only, and live fetch stays outside git

Status: accepted.

Context: the pipeline is meant to read postings from job board APIs as well as from the generator. Real posting text belongs to the boards and their employers, so the repo must not hold any, and a fetch command must not be able to write into the repo or to hammer a service.

Options:

- Scrape job pages with a browser or an HTML parser.
- Read only documented public JSON endpoints, test the readers on hand-written fixtures, and keep live fetching as a separate command that writes outside the repo.

Decision: the second option. `adapters.py` turns a parsed reply into raw posting dicts and has no network code. `fetch.py` holds the live part. The command needs `--out`, refuses a folder that resolves inside the repo (a symlink is followed first, and the `postings.jsonl` file inside the folder is checked the same way), sends at most one request per second (`MIN_REQUEST_GAP`), names the tool and the repo in the User-Agent, waits when a response has a `Retry-After` header (seconds or an HTTP date) or an `X-RateLimit-Remaining` header of 0, stops before the next request when `Retry-After` asks for more than `MAX_WAIT`, does not follow redirects, ignores proxy settings from the environment and caps the reply size. `LIVE_ALLOWED` in `config.py` marks a source as fixture-only when its terms forbid storing or redistributing data; the command then refuses it. The terms read are recorded in DATA.md with page address and date. Ids are `<source>-<source id>`, lowercased, with other characters turned into a dash. A hash suffix is added when the id is cut to 64 characters, when characters were replaced and when the id is shorter than 8 characters.

Consequence: tests use an injected fake fetcher and a fake clock, so no test opens a socket (`tests/test_sockets.py` checks that the guard is in place). Live replies are not checked by any test. The Lever date field is not in the README field table, so a live Lever run is unchecked against the docs.

Ids that differ only by case, such as `ABC` and `abc`, map to the same lowercase id, so the reader refuses the second one as a duplicate.
