# Decisions

One line per decision record in docs/adr.

- [ADR 1](docs/adr/0001-python-uv-strict-types.md): Python 3.12 with uv, strict types and small modules.
- [ADR 2](docs/adr/0002-schema-is-the-export-shape.md): the posting schema in this repo is the only export shape.
- [ADR 3](docs/adr/0003-seeded-generator-and-plan.md): a seeded synthetic generator with two template families, labels and a plan file.
- [ADR 4](docs/adr/0004-blocked-jaccard-dedup.md): dedup by exact hash and blocked Jaccard with one threshold constant, linked into groups.
- [ADR 5](docs/adr/0005-repost-and-stale-rules.md): earliest posting is kept, later copies are reposts, stale is a flag on kept postings.
- [ADR 6](docs/adr/0006-provider-interface.md): a provider is any object with `complete(prompt) -> str`; a fake one is built.
- [ADR 7](docs/adr/0007-reply-check-and-retries.md): replies are checked against the schema rules, with at most 2 retries that carry the previous error.
- [ADR 8](docs/adr/0008-sqlite-cache-of-outcomes.md): a SQLite cache of final outcomes, failed ones included, keyed by model, prompt version and text.
- [ADR 9](docs/adr/0009-regex-baseline-and-held-out-family.md): a regex baseline from family A phrasings, scored on both families apart.
- [ADR 10](docs/adr/0010-ollama-provider-loopback-only.md): the Ollama provider talks to a loopback address only, with no proxy and no redirects.
- [ADR 11](docs/adr/0011-saved-replies-and-replay.md): every model attempt is saved in order, and a replay provider feeds them back so the numbers are rebuilt without Ollama.
- [ADR 12](docs/adr/0012-state-file-and-incremental-runs.md): a state file of content hashes of exported postings gives the new, changed, unchanged and removed counts.
- [ADR 13](docs/adr/0013-adapters-read-documented-apis-only.md): adapters read documented public APIs only, and fetched data stays outside git.
- [ADR 14](docs/adr/0014-benchmark-checks-exact-duplicates-first.md): the benchmark compares exact duplicates between methods before it prints any timing.
- [ADR 15](docs/adr/0015-reproduce-check-of-readme-numbers.md): one script rebuilds the numbers in the README and fails when they differ.
