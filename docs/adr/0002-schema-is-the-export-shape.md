# ADR 2: The schema in this repo is the only export shape

Status: accepted.

Context: a separate search app reads the exported postings. The pipeline also needs fields that are not part of a posting, such as the stale flag and the failed extractions.

Options:

- Add pipeline fields to each exported record: one file to read, but the record shape grows and every consumer must ignore extra keys.
- Export only schema fields and write pipeline data to `report.json`.

Decision: the second option. `schemas/posting.schema.json` has `additionalProperties` set to false, so an extra key is a validation error. Its SHA-256 is recorded in DATA.md as a record. Two rules the schema cannot hold (salary order, and both salaries null or both set) live in the validator.

Consequence: a drift check against the search app copy belongs to the search app repo. A test in this repo compares the parsed schema with a hand-written structure and compares the recorded hash with the file.
