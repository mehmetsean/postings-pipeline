# ADR 9: Regex baseline next to every model result

Status: accepted.

Context: a model score means little without a simple floor. The generator writes two template families, and a baseline written from both would hide how it fails on new phrasings.

Options:

- Report only model results.
- A regex baseline written from family A phrasings, scored on family A and on family H apart.
- A baseline tuned on both families: a high score, but no held-out result.

Decision: the second option. The patterns read the family A sentences only (work mode, level, years, skills, salary). When no salary is found the baseline returns currency `USD`, the same rule the prompt gives. `scripts/eval.py` prints family A and family H as two tables, with the metric definitions in its header.

Consequence: on family A the baseline matches the template by construction, so that table shows the floor of a template reader, not skill on real text. The family H table is the held-out result. `test_regex_family_a_is_scored_apart_from_family_h` in `tests/test_evaluate.py` checks both tables.
