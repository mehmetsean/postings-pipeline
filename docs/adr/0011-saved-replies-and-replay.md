# ADR 11: Saved replies and the replay provider

Status: accepted.

Context: model accuracy numbers need a live model, but a reader without Ollama must be able to rebuild them. Replies can differ between machines, so the numbers must come from a recorded file, not from a new run.

Options:

- Cache outcomes only (ADR 8): it holds the final fields, not the failed attempts, so the retry path and the failure count cannot be rebuilt.
- Save every model attempt in call order in a JSONL file, and answer from it with a replay provider.
- Save replies by posting id: a changed prompt would still return an old reply and hide the change.

Decision: the second option. `data/replies.jsonl` has one line per attempt with model, prompt_version, posting_id, attempt (1 to 3), prompt_sha256 and reply. The replay provider is built with one model name. Its key is the model and the SHA-256 of the prompt text, and the n-th call for a key returns the n-th saved reply for that key, in file order. This also holds for postings with equal text, which send equal first prompts. Two models never share replies, because the model name is part of the key. A call with no saved reply is a `ProviderError` that names the model, the first 12 characters of the hash and the call number. A recorder wraps any provider, numbers the attempts of each posting and saves each reply. The file is written as ASCII JSON with every non-ASCII character escaped, to a temporary name and then renamed, next to a `NOTICE.txt`. The loader checks the shape of every line (keys, types, the attempt range, the hash form) and rejects duplicate keys, bad JSON and bytes that are not UTF-8. `scripts/eval.py --replies` scores the saved replies of each model for family A and family H.

Consequence: a changed prompt text changes the hash, so replay fails with a missing entry instead of returning an old reply. The prompt version is saved for reading and is not part of the key. The recorder and the replay provider are tested with scripted providers, a round trip and a property test of the file format. Recording needs Ollama and is run by hand with `scripts/record_replies.py`, never in tests or CI.
