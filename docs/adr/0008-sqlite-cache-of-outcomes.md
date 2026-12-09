# ADR 8: SQLite cache of final outcomes

Status: accepted.

Context: a rerun on unchanged text must not call the model again. A posting that failed after 3 attempts must not be asked again on every run either.

Options:

- Cache each model reply: a rerun still repeats the retry logic, and a failed posting has no single reply.
- Cache the final outcome per key in a SQLite file from the standard library, with the validated fields or the failed reason.
- A JSON file per posting: one file per key, no single place to read or clear.

Decision: the second option. The key is the SHA-256 of the JSON list of model name, prompt version and clean text, so the three parts cannot slide into each other. A prompt change needs a version bump by hand; a test checks that two versions and two models do not share a key. A stored row that is not valid JSON, has the wrong shape or fails the reply check is treated as a miss and replaced.

Consequence: a warm rerun makes zero provider calls, failed postings included, and a hypothesis test checks that the second call returns the stored outcome with no provider call. The cache has no expiry, so a failed outcome is cached permanently until the prompt version or model changes. Postings with the same clean text share one entry.

Later change: the connection uses `journal_mode=WAL` and `synchronous=NORMAL`. Each stored outcome is still committed on its own, so a run that stops on an error keeps what it stored. The difference is that a commit no longer waits for a full disk sync, which made a cold replay run about three times faster. A power cut can lose the last few stored outcomes, which only means those postings are asked again. The WAL side files are removed when the cache is closed.
