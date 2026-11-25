# ADR 10: Ollama provider, loopback only

Status: accepted.

Context: the extractor needs a real local model for the accuracy numbers. Prompts hold posting text, so they must not leave the machine by a mistake in a setting. Tests and CI must never need a server.

Options:

- Use any base URL the caller gives: one wrong setting sends posting text to another host.
- Accept only `http://localhost` or `http://127.0.0.1` with an optional port, checked with one full-match pattern, and refuse everything else with a `ProviderError`.
- Parse the URL with a URL library and compare the host: parsers can read userinfo and backslash forms differently from the client that sends the request.

Decision: the second option. The pattern allows no user info, path, query or fragment, and the port must be at most 65535. The client is built with no proxy settings from the environment and with redirects off, so a loopback address cannot be forwarded elsewhere. The request goes to `/api/generate` with `stream` false, `format` "json" and `options.temperature` 0. The request also sets `think` to false by default. In a manual check on this Mac (Ollama 0.40.14, qwen3:8b), a request with thinking on and the JSON format returned an empty JSON object, so thinking is off. A `<think>` block in a reply text is still removed by the reply parser, and a test checks it. A connection error, a timeout, a status other than 200, a body that is not JSON and a body with no text in `response` each become a `ProviderError` with a short message. The error is raised to the caller and nothing is cached, as in ADR 6.

Consequence: unit tests use an httpx `MockTransport` and the test suite still blocks sockets. Only `provider.py` imports httpx and the Ollama class, and a test checks the other modules. The provider keeps no history between calls, so a retry prompt carries its own context (ADR 7). A model name that Ollama does not have comes back as a status error. Temperature 0 does not promise identical replies on every machine, so the saved replies of ADR 11 are the record that the numbers are rebuilt from.
