# ADR 14: The benchmark checks exact duplicates before it prints timings

Status: accepted.

Context: a timing table is only a fair comparison when the compared methods find the same exact duplicates. A fast method that finds fewer exact duplicates is not faster at the same job.

Options:

- Print the timings and mention a difference in the notes.
- Compare the exact duplicate sets first and stop without any timing when they differ.

Decision: the second option. `benchmarks/run.py` compares the exact duplicate pairs of blocking and all pairs on the sample, and the exact duplicate groups of the baseline loop and the pipeline at full size. A difference ends the run with an error and prints no timing. Near duplicates are different: all pairs also links pairs with different company or title text, so the script prints the gap and still prints timings. Each method runs in its own process, so peak memory from `ru_maxrss` (bytes on macOS, kilobytes on Linux) belongs to one method. The script refuses a scratch folder inside the repo or the temp folder.

Consequence: tests check the unit conversion, the scratch refusal, the stop on a different exact set, and a small run that prints every row. The model rows replay saved replies, so they time the pipeline and the cache, not a live model.
