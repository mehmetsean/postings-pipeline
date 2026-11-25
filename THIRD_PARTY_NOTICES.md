# Third-party notices

Runtime dependencies: jsonschema (pinned 4.26.0), httpx (pinned 0.28.1) and rfc3986-validator (pinned 0.1.1). Dev tools: pytest, pytest-cov, hypothesis, ruff, mypy and types-jsonschema. The build tool hatchling (1.33.0) builds the package. Each keeps its own license. Packages these install keep their own licenses too. Licenses as listed in the installed package metadata (check: `python scripts/list_licenses.py`):

- jsonschema 4.26.0: MIT
- httpx 0.28.1: BSD-3-Clause
- rfc3986-validator 0.1.1: MIT (the metadata reads "MIT license")
- httpcore 1.0.9: BSD-3-Clause (installed by httpx)
- h11 0.16.0: MIT (installed by httpx)
- anyio 4.16.0: MIT (installed by httpx)
- certifi 2026.11.20: MPL-2.0 (installed by httpx)
- idna 3.20: BSD-3-Clause (installed by httpx)
- pytest: MIT
- pytest-cov: MIT
- hypothesis: MPL-2.0
- ruff: MIT
- mypy: MIT
- types-jsonschema: Apache-2.0

hatchling is the build backend and is not installed in the check environment. Its license is MIT. Check: `gh api repos/pypa/hatch/license --jq .license.spdx_id`.

Models: `qwen3:8b` and `llama3.2:3b` run in a local Ollama and are not part of this repository. Each keeps its own license (check: `ollama show qwen3:8b --license` prints the Apache License 2.0, `ollama show llama3.2:3b --license` prints the Llama 3.2 Community License Agreement). The saved replies in `data/replies.jsonl` are model output. Built with Llama: the `llama3.2:3b` replies come from a model under the Llama 3.2 Community License. Ollama is a separate program and is not installed by this package.
