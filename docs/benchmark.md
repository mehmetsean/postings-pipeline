# Extraction benchmark

Status: this file holds the extraction accuracy table. The dedup and 100,000 posting runs are planned and are not in this file yet.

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
| Machine | Apple M4, 16 GB RAM, macOS |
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
