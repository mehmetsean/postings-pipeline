# ADR 6: Provider interface

Status: accepted.

Context: extraction needs a model, but tests and CI must run with no model, no network and no account. A later step adds a local Ollama model, and a remote model class is possible later.

Options:

- Call one model client from the extractor: simple, but every test needs that client or a patch of it.
- A `Provider` protocol with one method, `complete(prompt) -> str`, and the extractor takes any object that has it.
- A larger interface with options such as temperature and a system prompt: more to fake in tests.

Decision: the second option. The built provider is `FakeProvider`: scripted replies in order, a call counter, a list of the prompts it saw, and a `ProviderError` when the replies run out. The extractor and the cache never import a concrete model class. A provider error is not a bad reply: it is raised to the caller and nothing is cached.

Consequence: tests check retries, caching and failure with scripted text only. The Ollama provider and the replay provider are planned and are not built.
