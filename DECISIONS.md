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
