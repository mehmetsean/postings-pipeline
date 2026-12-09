# Extraction benchmark

Status: this file holds the extraction accuracy table and, in the last section, the dedup, normalize and throughput benchmark on 100,000 postings.

All numbers come from synthetic data: seed 1, 500 postings from the seeded generator. Family A is the template family the regex baseline was written against. Family H is a held-out family of templates the baseline never saw. A saved reply is one model answer; the replay provider feeds them back, so no Ollama is needed to check the table.

## Check it

1. Make the data: `make data OUT=DIR`
2. Score: `python scripts/eval.py DIR --replies data/replies.jsonl`
3. The test `tests/test_saved_replies.py` compares this table with the printed numbers.

## Models and machine

| Item | Value |
| --- | --- |
| Model `qwen3:8b` | digest 500a1f067a9f, 8.2B parameters, Q4_K_M |
| Model `llama3.2:3b` | digest a80c4f17acd5, 3.2B parameters, Q4_K_M |
| Ollama | 0.40.14 |
| Machine | Apple M4, 16 GB RAM, macOS 27.2.1 |
| Python | 3.12.13 |
| Request | temperature 0, JSON format, think off, prompt version v1 |

The model digests, versions and machine line above were read by hand when the replies were recorded. Check the models with `ollama show MODEL` and `ollama --version`. No test covers them.

The scoring script also prints how many postings failed for each model and family. The saved replies of both models have no failed posting in this run, so the low llama3.2:3b salary scores in family H are wrong values, not missing answers.

## Accuracy by field

Columns: exact match, precision, recall. Skills have no exact match, so that cell is shown as -.

| Extractor | Family | Field | Exact | Precision | Recall |
| --- | --- | --- | --- | --- | --- |
| regex | A | remote_policy | 1.000 | 1.000 | 1.000 |
| regex | A | seniority | 1.000 | 1.000 | 1.000 |
| regex | A | salary_min | 1.000 | 1.000 | 1.000 |
| regex | A | salary_max | 1.000 | 1.000 | 1.000 |
| regex | A | currency | 1.000 | 1.000 | 1.000 |
| regex | A | skills | - | 1.000 | 1.000 |
| regex | A | years_experience | 1.000 | 1.000 | 1.000 |
| regex | H | remote_policy | 0.000 | n/a | 0.000 |
| regex | H | seniority | 0.000 | n/a | 0.000 |
| regex | H | salary_min | 0.333 | n/a | 0.000 |
| regex | H | salary_max | 0.333 | n/a | 0.000 |
| regex | H | currency | 0.553 | 0.553 | 0.553 |
| regex | H | skills | - | n/a | 0.000 |
| regex | H | years_experience | 0.239 | n/a | 0.000 |
| llama3.2:3b | A | remote_policy | 1.000 | 1.000 | 1.000 |
| llama3.2:3b | A | seniority | 1.000 | 1.000 | 1.000 |
| llama3.2:3b | A | salary_min | 0.992 | 0.988 | 0.988 |
| llama3.2:3b | A | salary_max | 1.000 | 1.000 | 1.000 |
| llama3.2:3b | A | currency | 0.979 | 0.979 | 0.979 |
| llama3.2:3b | A | skills | - | 1.000 | 1.000 |
| llama3.2:3b | A | years_experience | 0.970 | 1.000 | 0.959 |
| llama3.2:3b | H | remote_policy | 0.686 | 0.686 | 0.686 |
| llama3.2:3b | H | seniority | 1.000 | 1.000 | 1.000 |
| llama3.2:3b | H | salary_min | 0.674 | 0.525 | 0.540 |
| llama3.2:3b | H | salary_max | 0.674 | 0.525 | 0.540 |
| llama3.2:3b | H | currency | 0.989 | 0.989 | 0.989 |
| llama3.2:3b | H | skills | - | 0.990 | 1.000 |
| llama3.2:3b | H | years_experience | 0.932 | 1.000 | 0.910 |
| qwen3:8b | A | remote_policy | 1.000 | 1.000 | 1.000 |
| qwen3:8b | A | seniority | 1.000 | 1.000 | 1.000 |
| qwen3:8b | A | salary_min | 1.000 | 1.000 | 1.000 |
| qwen3:8b | A | salary_max | 1.000 | 1.000 | 1.000 |
| qwen3:8b | A | currency | 1.000 | 1.000 | 1.000 |
| qwen3:8b | A | skills | - | 1.000 | 1.000 |
| qwen3:8b | A | years_experience | 1.000 | 1.000 | 1.000 |
| qwen3:8b | H | remote_policy | 1.000 | 1.000 | 1.000 |
| qwen3:8b | H | seniority | 1.000 | 1.000 | 1.000 |
| qwen3:8b | H | salary_min | 1.000 | 1.000 | 1.000 |
| qwen3:8b | H | salary_max | 1.000 | 1.000 | 1.000 |
| qwen3:8b | H | currency | 1.000 | 1.000 | 1.000 |
| qwen3:8b | H | skills | - | 0.947 | 1.000 |
| qwen3:8b | H | years_experience | 0.992 | 0.990 | 1.000 |

## Dedup, normalize and throughput benchmark

Status: measured. The script is `benchmarks/run.py`. Every number below was printed by it, in three runs one after the other on one machine. Seconds differ between runs; the tables show all three. The raw output of the three runs is in `docs/benchmark-runs.txt` and the tables below are copied from it.

Machine: macOS 27.2.1, Apple M4, 16 GB RAM, Python 3.12.13

The script printed Darwin on this line; it was edited by hand to macOS after the runs.

### Check it

1. Check free space: `df -h ~ /Volumes/DevData`
2. Install: `make setup`
3. Run (slow, the all pairs row is the longest): `python benchmarks/run.py --scratch DIR`. DIR must be outside the repo and outside the temp folder. The script writes its data sets under `DIR/postings-pipeline-bench` and a small cache folder per run, and prints the tables.
4. Small version for a quick look: `python benchmarks/run.py --scratch DIR --n 3000 --sample 800 --model-sample 20`. The options are checked before any job starts: `--n` from 20 to 1,000,000, `--sample` from 20 to 50,000 and smaller than `--n`, `--model-sample` from 1 to 500.
5. The tests in `tests/test_benchmark.py` run a small version, the unit conversion, the scratch refusal and the stop on a different exact duplicate set.

### Data and checks

- 100,000 postings from the seeded generator in repeat mode (seed 7), 5,000 postings for the all pairs comparison (seed 8, repeat mode, a separate generator run, not a cut of the large one), and the seed 1 run of 500 postings for the model rows. The folders sit under the scratch folder, never in the repo.
- Block size b at 100,000 postings: largest block 13 postings, average 2.40 postings per block (41,692 blocks). Repeat mode keeps b small by design, so the blocking numbers below are for small blocks.
- Exact duplicate check, run before any timing is printed: blocking and all pairs find the same 450 exact duplicate pairs on the 5,000 sample. The baseline loop and the pipeline find the same exact duplicate groups at 100,000 postings (18,000 postings sit in a group with at least one other posting). A difference stops the script with no timing.
- Near duplicates: on the 5,000 sample, blocking joins 650 postings to an earlier posting and all pairs joins 763. The gap of 113 postings holds pairs whose company or title text differs (they land in another block). It may also hold links between unrelated postings that share template text at the threshold in `DEDUP_THRESHOLD`. The script does not split the two. `tests/test_benchmark.py` checks on the seed 1 run that every planted expected miss is found by all pairs and not by blocking, and that all pairs finds at least that many.
- The baseline loop lowercases, collapses whitespace and hashes with SHA-256 into a dict. It has no NFKC, no HTML strip and no company or location rules, so it does less work than the pipeline path. Its speed advantage is not a fair speed comparison.
- Peak memory is `ru_maxrss` of the process of one method (bytes on macOS, kilobytes on Linux, converted by platform). It includes loading the data, so the four 100,000 posting rows share one value.

### Dedup, normalize and regex

| Method | Postings | Seconds, run 1 | Seconds, run 2 | Seconds, run 3 | Postings per second, run 3 | Peak MB, run 3 |
| --- | --- | --- | --- | --- | --- | --- |
| dedup, blocking plus Jaccard (sample) | 5000 | 0.053 | 0.054 | 0.055 | 91,311 | 67 |
| dedup, all pairs (sample) | 5000 | 53.398 | 56.270 | 54.546 | 92 | 136 |
| dedup, blocking plus Jaccard | 100000 | 1.648 | 1.682 | 1.681 | 59,497 | 510 |
| normalize and exact dedup, baseline loop | 100000 | 0.342 | 0.348 | 0.342 | 292,676 | 510 |
| normalize and exact dedup, pipeline | 100000 | 0.583 | 0.583 | 0.586 | 170,579 | 510 |
| extraction, regex baseline | 100000 | 0.526 | 0.519 | 0.523 | 191,070 | 510 |

All pairs on 5,000 postings takes 1008, 1042 and 992 times longer than blocking on the same sample in runs 1, 2 and 3 (the printed seconds divided: 53.398 by 0.053, 56.270 by 0.054, 54.546 by 0.055). All pairs is not run at 100,000 postings.

### Model replay

The model rows replay the saved replies in `data/replies.jsonl` on the first 200 postings of the seed 1 run. They time the pipeline, the reply check and the SQLite cache. They do not time a live model, so the rates say nothing about Ollama speed. Cold means an empty cache; warm means the cache of the cold run.

| Method | Postings | Seconds, run 1 | Seconds, run 2 | Seconds, run 3 | Postings per minute, run 3 | Peak MB, run 3 |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3:8b, cache cold | 200 | 0.259 | 0.114 | 0.097 | 123,949 | 39 |
| qwen3:8b, cache warm | 200 | 0.008 | 0.008 | 0.008 | 1,488,249 | 38 |
| llama3.2:3b, cache cold | 200 | 0.182 | 0.105 | 0.088 | 136,228 | 39 |
| llama3.2:3b, cache warm | 200 | 0.008 | 0.008 | 0.008 | 1,485,685 | 39 |

- Cold runs: qwen3:8b made 196 model calls and had 4 cache hits (postings with the same text); llama3.2:3b made 197 calls and had 4 hits. None failed.
- Warm runs: 0 model calls and 200 cache hits for both models.
- The cold seconds are the least stable numbers. The cache commits to disk after every posting, and the scratch folder sits on an external disk. Run 1 is the slowest cold run for both models (0.259 and 0.182 seconds against 0.097 and 0.088 in run 3). The cause was not measured.

### Limits

- One Mac, three runs, one data seed per set. No confidence interval is given.
- The benchmark has no incremental timing row. The claims about incremental runs (a warm rerun makes no model call and writes the same bytes, a changed text asks for one call) rest on `tests/test_incremental.py`, not on a timing.
- Synthetic postings from templates. Real text may have larger blocks and different timing.
- The Ollama version and model tags in the table above belong to the extraction accuracy run, not to this benchmark.
