# Decisions

One line per decision record in docs/adr.

- [ADR 1](docs/adr/0001-python-uv-strict-types.md): Python 3.12 with uv, strict types and small modules.
- [ADR 2](docs/adr/0002-schema-is-the-export-shape.md): the posting schema in this repo is the only export shape.
- [ADR 3](docs/adr/0003-seeded-generator-and-plan.md): a seeded synthetic generator with two template families, labels and a plan file.
- [ADR 4](docs/adr/0004-blocked-jaccard-dedup.md): dedup by exact hash and blocked Jaccard with one threshold constant, linked into groups.
- [ADR 5](docs/adr/0005-repost-and-stale-rules.md): earliest posting is kept, later copies are reposts, stale is a flag on kept postings.
