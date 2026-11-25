# ADR 4: Dedup by exact hash and blocked Jaccard, linked into groups

Status: accepted.

Context: the pipeline must find exact duplicates, near duplicates and reposts in one pass over the full set, with one threshold that tests, scoring and later benchmarks all read.

Options:

- All pairs with word-shingle Jaccard: the cost grows with the square of the number of postings times the words in a posting. It is kept as a reference for small sizes in the planned benchmark.
- MinHash with locality sensitive hashing: signatures are linear in the input, the result is approximate, and it adds two settings (bands and rows). It is a reference option and is not built.
- Block on the normalized (company, title) key, then 3-word shingle Jaccard inside each block.

Decision: the third option, plus an exact hash link. The hash is SHA-256 of the block key and the lowercase clean description; posted_date is left out, so a repost is also an exact hash match, and the text is compared again on a hash match. Two postings are linked when their hashes match or their Jaccard inside one block is at least `DEDUP_THRESHOLD` in `src/postings_pipeline/config.py`. Links are joined into connected components, so a chain A~B, B~C is one group. Cost is linear in the text for blocking plus the sum of squared block sizes times the words per posting.

Consequence: a near duplicate whose title or company text changed lands in another block and is missed; the generator marks these as expected misses and the scoring script reports recall with and without them. Hard negatives share a block and differ in body, so they stay apart while the threshold is above their Jaccard. The threshold is tuned on seed 2 by `scripts/eval_dedup.py` and the tuned value is the only copy. A test derives the tuned value again and compares it with the constant.
