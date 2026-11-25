# ADR 3: Seeded generator with two template families, labels and a plan file

Status: accepted.

Context: precision and recall need true answers, and the repo must hold no real posting text.

Options:

- Real postings with hand labels: realistic text, but it brings terms of use questions and a labeling effort.
- Synthetic postings from word lists and templates, with the true field values written at the same time.

Decision: the second option. The generator writes `postings.jsonl`, `labels.jsonl` and `plan.json`. The plan lists each planted case: exact duplicates, near duplicates, reposts, stale postings, postings at exactly 60 days, and hard negatives with the same company and title but a different place and body. A near duplicate with changed title or company text is marked as an expected miss. Two template families exist: family A is used while the regex baseline and the prompt are written, and family H uses different phrasings and is kept apart.

Consequence: accuracy numbers describe template text, not real postings. Family H holds out templates to reduce template leakage; no leakage measurement exists yet. Every count in a test is derived from the plan entries, and tests state the planted counts for 500 postings as literals next to the derived ones.
